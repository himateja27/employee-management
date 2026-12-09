import { useCallback, useEffect, useState } from 'react'
import { ArrowDownUp, ArrowLeft, ArrowRight, BriefcaseBusiness, Check, ChevronDown, CircleAlert, Database, LayoutGrid, LoaderCircle, Pencil, Plus, RefreshCw, Search, Trash2, UsersRound, X } from 'lucide-react'
import './App.css'

const PAGE_SIZE = 10
const emptyForm = { employee_id: '', employee_name: '', salary: '' }
const numberFormat = new Intl.NumberFormat('en-US')

class SignInRequired extends Error {}

async function request(path, options = {}) {
  const headers = new Headers(options.headers)
  if (options.method && options.method !== 'GET') headers.set('X-Employee-Request', '1')
  let response
  try {
    response = await fetch(path, { ...options, headers })
  } catch (error) {
    if (error.name === 'AbortError') throw error
    throw new Error('Unable to reach the employee service.')
  }
  if (!response.ok) {
    const { detail } = (await response.json().catch(() => null)) ?? {}
    if (response.status === 401) throw new SignInRequired(typeof detail === 'string' ? detail : 'Sign in required.')
    if (response.status === 503 && path === '/session') throw new Error('Employee sign-in is unavailable. Try again later.')
    if (response.status === 409) throw new Error('An employee with this ID already exists.')
    if (response.status === 404) {
      if (/^\/employees\/-?\d+$/.test(path) && detail === 'Employee not found') {
        throw new Error('This employee no longer exists.')
      }
      throw new Error('The employee service route is unavailable.')
    }
    if (response.status === 422) throw new Error('Check the employee details and try again.')
    if (response.status === 503) throw new Error('The employee database is unavailable. Try again later.')
    throw new Error(typeof detail === 'string' && response.status < 500 ? detail : 'The employee service could not complete the request. Try again later.')
  }
  if (response.status === 204) return null
  if (!response.headers.get('Content-Type')?.includes('application/json')) {
    throw new Error('The employee service returned an unexpected response.')
  }
  return response.json().catch(() => {
    throw new Error('The employee service returned an unexpected response.')
  })
}

function initials(name) {
  return name ? name.trim().split(/\s+/).slice(0, 2).map((part) => part[0]).join('').toUpperCase() || '?' : '?'
}

function App() {
  const [signedIn, setSignedIn] = useState(null)
  const [password, setPassword] = useState('')
  const [signInError, setSignInError] = useState('')
  const [signingIn, setSigningIn] = useState(false)

  useEffect(() => {
    const controller = new AbortController()
    request('/session', { signal: controller.signal })
      .then(() => setSignedIn(true))
      .catch((error) => {
        if (error.name === 'AbortError') return
        setSignedIn(false)
        if (!(error instanceof SignInRequired)) setSignInError(error.message)
      })
    return () => controller.abort()
  }, [])

  const requestEmployee = useCallback(async (path, options) => {
    try {
      return await request(path, options)
    } catch (error) {
      if (error instanceof SignInRequired) setSignedIn(false)
      throw error
    }
  }, [])

  async function signIn(event) {
    event.preventDefault()
    setSigningIn(true)
    setSignInError('')
    try {
      await request('/session', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ password }),
      })
      setSignedIn(true)
    } catch (error) {
      setSignInError(error.message)
    } finally {
      setPassword('')
      setSigningIn(false)
    }
  }

  async function signOut() {
    await requestEmployee('/session', { method: 'DELETE' })
    setSignedIn(false)
  }

  if (signedIn) return <EmployeeDirectory requestEmployee={requestEmployee} onSignOut={signOut} />

  return (
    <main className="sign-in">
      <section className="modal" aria-labelledby="sign-in-title">
        <span className="modal-icon"><UsersRound size={22} /></span>
        <h1 id="sign-in-title">Employee directory</h1>
        {signedIn === null ? <p role="status">Checking your session…</p> : (
          <form onSubmit={signIn} aria-busy={signingIn}>
            <label className="field">
              Password
              <input type="password" name="password" autoComplete="current-password" value={password} onChange={(event) => setPassword(event.target.value)} required maxLength={256} disabled={signingIn} />
            </label>
            {signInError && <p className="form-error" role="alert">{signInError}</p>}
            <button className="button primary" type="submit" disabled={signingIn}>{signingIn ? 'Signing in…' : 'Sign in'}</button>
          </form>
        )}
      </section>
    </main>
  )
}

function EmployeeDirectory({ requestEmployee, onSignOut }) {
  const [employees, setEmployees] = useState([])
  const [offset, setOffset] = useState(0)
  const [refresh, setRefresh] = useState(0)
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState('')
  const [filter, setFilter] = useState('')
  const [modal, setModal] = useState(null)
  const [form, setForm] = useState(emptyForm)
  const [formError, setFormError] = useState('')
  const [saving, setSaving] = useState(false)
  const [notice, setNotice] = useState(null)
  const [openingId, setOpeningId] = useState(null)
  const [signingOut, setSigningOut] = useState(false)

  useEffect(() => {
    const controller = new AbortController()
    async function load() {
      setLoading(true)
      setLoadError('')
      try {
        const data = await requestEmployee(`/employees?limit=${PAGE_SIZE + 1}&offset=${offset}`, { signal: controller.signal })
        setEmployees(data)
      } catch (error) {
        if (error.name !== 'AbortError') {
          setEmployees([])
          setLoadError(error.message)
        }
      } finally {
        if (!controller.signal.aborted) setLoading(false)
      }
    }
    load()
    return () => controller.abort()
  }, [offset, refresh, requestEmployee])

  useEffect(() => {
    if (!modal) return undefined
    function onKeyDown(event) {
      if (event.key === 'Escape' && !saving) setModal(null)
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [modal, saving])

  const pageEmployees = employees.slice(0, PAGE_SIZE)
  const visibleEmployees = pageEmployees.filter((employee) => `${employee.employee_id} ${employee.employee_name ?? ''}`.toLowerCase().includes(filter.toLowerCase()))
  const hasNext = employees.length > PAGE_SIZE

  async function signOut() {
    setSigningOut(true)
    try {
      await onSignOut()
    } catch (error) {
      setNotice({ message: error.message, error: true })
    } finally {
      setSigningOut(false)
    }
  }

  function showCreate() {
    setForm(emptyForm)
    setFormError('')
    setNotice(null)
    setModal({ type: 'create' })
  }

  async function showEdit(employee) {
    setOpeningId(employee.employee_id)
    setNotice(null)
    try {
      const current = await requestEmployee(`/employees/${employee.employee_id}`)
      setForm({ employee_id: String(current.employee_id), employee_name: current.employee_name ?? '', salary: current.salary == null ? '' : String(current.salary) })
      setFormError('')
      setModal({ type: 'edit', employee: current })
    } catch (error) {
      setNotice({ message: error.message, error: true })
    } finally {
      setOpeningId(null)
    }
  }

  function showDelete(employee) {
    setFormError('')
    setNotice(null)
    setModal({ type: 'delete', employee })
  }

  function updateField(event) {
    setForm({ ...form, [event.target.name]: event.target.value })
    setFormError('')
  }

  async function saveEmployee(event) {
    event.preventDefault()
    const isEdit = modal.type === 'edit'
    const previous = modal.employee
    const data = {}
    const id = Number(form.employee_id)
    const salary = Number(form.salary)
    const nameChanged = !isEdit || form.employee_name !== (previous.employee_name ?? '')
    const salaryChanged = !isEdit || form.salary !== (previous.salary == null ? '' : String(previous.salary))

    if (!isEdit && (!form.employee_id.trim() || !Number.isInteger(id) || id < -2147483648 || id > 2147483647)) {
      setFormError('Enter an employee ID within the signed integer range.')
      return
    }
    if (nameChanged && (form.employee_name.length < 1 || form.employee_name.length > 50)) {
      setFormError('Name must be between 1 and 50 characters.')
      return
    }
    if (salaryChanged && (!form.salary.trim() || !Number.isInteger(salary) || salary < 0 || salary > 2147483647)) {
      setFormError('Salary must be a whole number between 0 and 2,147,483,647.')
      return
    }
    if (!isEdit) data.employee_id = id
    if (nameChanged) data.employee_name = form.employee_name
    if (salaryChanged) data.salary = salary
    if (isEdit && !Object.keys(data).length) {
      setFormError('Change the name or salary before saving.')
      return
    }
    setSaving(true)
    setFormError('')
    try {
      await requestEmployee(isEdit ? `/employees/${id}` : '/employees', {
        method: isEdit ? 'PATCH' : 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(data),
      })
      setModal(null)
      setNotice({ message: isEdit ? 'Employee updated.' : 'Employee added.' })
      setRefresh((value) => value + 1)
    } catch (error) {
      setFormError(error.message)
    } finally {
      setSaving(false)
    }
  }

  async function deleteEmployee() {
    setSaving(true)
    setFormError('')
    try {
      await requestEmployee(`/employees/${modal.employee.employee_id}`, { method: 'DELETE' })
      setModal(null)
      setNotice({ message: 'Employee deleted.' })
      if (pageEmployees.length === 1 && offset > 0) setOffset(Math.max(0, offset - PAGE_SIZE))
      else setRefresh((value) => value + 1)
    } catch (error) {
      setFormError(error.message)
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand"><span className="brand-mark"><UsersRound size={20} strokeWidth={2.2} /></span><span>people<span className="brand-dot">.</span><small>WORKSPACE</small></span></div>
        <div className="sidebar-label">WORKSPACE</div>
        <div className="nav-item"><LayoutGrid size={18} /><span>Employee directory</span><span className="nav-active" /></div>
        <div className="sidebar-bottom"><span className="sidebar-bottom-icon"><BriefcaseBusiness size={17} /></span><div><strong>People workspace</strong><small>Employee management</small></div><ChevronDown size={16} /></div>
      </aside>

      <main className="main">
        <header className="topbar"><div className="breadcrumb"><span>Workspace</span><span className="crumb-separator">/</span><strong>Employees</strong></div><button className="button secondary" type="button" onClick={signOut} disabled={signingOut}>{signingOut ? 'Signing out…' : 'Sign out'}</button></header>
        <div className="content">
          <div className="page-heading"><div><div className="eyebrow"><span /> PEOPLE MANAGEMENT</div><h1>Employees<span>.</span></h1><p>Your people, all in one place.</p></div><button className="button primary" onClick={showCreate}><Plus size={18} /> Add employee</button></div>
          <div className="summary-strip"><div className="summary-icon"><UsersRound size={20} /></div><div><span className="summary-label">EMPLOYEE DIRECTORY</span><strong>{loading ? 'Loading records' : loadError ? 'Connection unavailable' : `${pageEmployees.length} ${pageEmployees.length === 1 ? 'employee' : 'employees'} on this page`}</strong></div><div className="summary-decoration"><span /><span /><span /><span /></div></div>
          <section className="directory" aria-labelledby="directory-title">
            <div className="section-heading"><div><div className="section-kicker">YOUR WORKSPACE <span>/</span> PEOPLE</div><h2 id="directory-title">Employee directory</h2></div><span className="page-badge">PAGE {Math.floor(offset / PAGE_SIZE) + 1}</span></div>
            <div className="table-toolbar"><label className="search-box"><Search size={17} /><input value={filter} onChange={(event) => setFilter(event.target.value)} placeholder="Filter this page" aria-label="Filter employees on this page" />{filter && <button className="search-clear" onClick={() => setFilter('')} aria-label="Clear filter" title="Clear filter"><X size={15} /></button>}</label><button className="icon-button refresh-button" onClick={() => setRefresh((value) => value + 1)} title="Refresh employees" aria-label="Refresh employees" disabled={loading}><RefreshCw size={17} className={loading ? 'spin' : ''} /></button></div>
            {notice && <div className={`notice ${notice.error ? 'notice-error' : ''}`} role={notice.error ? 'alert' : 'status'}>{notice.error ? <CircleAlert size={16} /> : <Check size={16} />}{notice.message}<button onClick={() => setNotice(null)} aria-label="Dismiss notification" title="Dismiss"><X size={15} /></button></div>}
            {loadError ? <div className="empty-state error-state" role="alert"><div className="empty-icon error-icon"><CircleAlert size={23} /></div><h3>Could not load employees</h3><p>{loadError}</p><button className="button secondary" onClick={() => setRefresh((value) => value + 1)}><RefreshCw size={16} /> Try again</button></div> : loading ? <div className="empty-state"><LoaderCircle className="spin" size={24} /><p>Loading employees...</p></div> : pageEmployees.length === 0 ? <div className="empty-state"><div className="empty-icon"><UsersRound size={24} /></div><h3>{offset ? 'No more employees' : 'No employees yet'}</h3><p>{offset ? 'Return to the previous page to see employees.' : 'Add your first employee to get started.'}</p>{offset ? <button className="button secondary" onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}><ArrowLeft size={16} /> Previous page</button> : <button className="button secondary" onClick={showCreate}><Plus size={16} /> Add employee</button>}</div> : <>
              <div className="table-wrap"><table><thead><tr><th>EMPLOYEE <ArrowDownUp size={12} /></th><th>EMPLOYEE ID</th><th>SALARY</th><th className="action-heading">ACTIONS</th></tr></thead><tbody>{visibleEmployees.map((employee) => <tr key={employee.employee_id}><td data-label="Employee"><div className="person"><span className={`avatar avatar-${Math.abs(employee.employee_id) % 4}`}>{initials(employee.employee_name)}</span><div><strong>{employee.employee_name ?? 'Not provided'}</strong><span>Employee</span></div></div></td><td data-label="Employee ID"><span className="employee-id">{employee.employee_id}</span></td><td data-label="Salary"><span className="salary">{employee.salary == null ? <span className="muted">Not provided</span> : numberFormat.format(employee.salary)}</span></td><td data-label="Actions"><div className="row-actions"><button className="icon-button" onClick={() => showEdit(employee)} disabled={openingId !== null} title="Edit employee" aria-label={`Edit ${employee.employee_name ?? `employee ${employee.employee_id}`}`}>{openingId === employee.employee_id ? <LoaderCircle size={16} className="spin" /> : <Pencil size={16} />}</button><button className="icon-button delete-action" onClick={() => showDelete(employee)} title="Delete employee" aria-label={`Delete ${employee.employee_name ?? `employee ${employee.employee_id}`}`}><Trash2 size={16} /></button></div></td></tr>)}</tbody></table></div>
              {visibleEmployees.length === 0 && <div className="no-results">No employees match this filter.</div>}
              <div className="pagination"><span>Showing <strong>{visibleEmployees.length}</strong> of <strong>{pageEmployees.length}</strong> on this page</span><div><button className="page-button" disabled={offset === 0 || loading} onClick={() => { setOffset(Math.max(0, offset - PAGE_SIZE)); setFilter('') }} aria-label="Previous page" title="Previous page"><ArrowLeft size={16} /></button><span className="current-page">{Math.floor(offset / PAGE_SIZE) + 1}</span><button className="page-button" disabled={!hasNext || loading} onClick={() => { setOffset(offset + PAGE_SIZE); setFilter('') }} aria-label="Next page" title="Next page"><ArrowRight size={16} /></button></div></div>
            </>}
          </section>
          <footer className="footer"><span>PEOPLE WORKSPACE <span className="footer-dot">/</span> EMPLOYEE DIRECTORY</span><span><Database size={14} /> Employee service</span></footer>
        </div>
      </main>
      {modal && <div className="modal-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget && !saving) setModal(null) }}><div className="modal" role="dialog" aria-modal="true" aria-labelledby="modal-title"><div className="modal-top"><span className={`modal-icon ${modal.type === 'delete' ? 'danger-icon' : ''}`}>{modal.type === 'delete' ? <Trash2 size={20} /> : <UsersRound size={20} />}</span><button className="icon-button" onClick={() => setModal(null)} disabled={saving} aria-label="Close dialog" title="Close dialog"><X size={19} /></button></div>{modal.type === 'delete' ? <><div className="modal-kicker">REMOVE EMPLOYEE</div><h2 id="modal-title">Delete employee?</h2><p className="modal-description">This will permanently remove <strong>{modal.employee.employee_name ?? `employee ${modal.employee.employee_id}`}</strong> from the directory.</p>{formError && <div className="form-error" role="alert"><CircleAlert size={16} />{formError}</div>}<div className="modal-actions"><button className="button secondary" onClick={() => setModal(null)} disabled={saving}>Cancel</button><button className="button danger" onClick={deleteEmployee} disabled={saving}>{saving ? 'Deleting...' : 'Delete employee'}</button></div></> : <form onSubmit={saveEmployee}><div className="modal-kicker">{modal.type === 'create' ? 'NEW RECORD' : 'EMPLOYEE RECORD'}</div><h2 id="modal-title">{modal.type === 'create' ? 'Add employee' : 'Edit employee'}</h2><p className="modal-description">{modal.type === 'create' ? 'Enter the details for this employee.' : 'Update the employee details below.'}</p><label className="field">Employee ID<input name="employee_id" type="number" step="1" min="-2147483648" max="2147483647" value={form.employee_id} onChange={updateField} disabled={modal.type === 'edit'} required autoFocus={modal.type === 'create'} /><span>{modal.type === 'edit' ? 'Employee ID cannot be changed.' : 'A unique ID for this employee.'}</span></label><label className="field">Full name<input name="employee_name" type="text" maxLength="50" value={form.employee_name} onChange={updateField} required={modal.type === 'create'} autoFocus={modal.type === 'edit'} placeholder="e.g. Alex Morgan" /></label><label className="field">Salary<input name="salary" type="number" min="0" max="2147483647" step="1" value={form.salary} onChange={updateField} required={modal.type === 'create'} placeholder="e.g. 85000" /></label>{formError && <div className="form-error" role="alert"><CircleAlert size={16} />{formError}</div>}<div className="modal-actions"><button className="button secondary" type="button" onClick={() => setModal(null)} disabled={saving}>Cancel</button><button className="button primary" type="submit" disabled={saving}>{saving ? 'Saving...' : modal.type === 'create' ? 'Add employee' : 'Save changes'}</button></div></form>}</div></div>}
    </div>
  )
}

export default App
