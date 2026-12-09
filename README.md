# Employee API

This API uses the existing `employee` table in TiDB. It does not create, migrate, or modify the schema on startup. The database user needs permission to select, insert, update, and delete rows. Connections use the CA bundle specified by `TIDB_CA_PATH` and verify both the server certificate and hostname; use the actual TiDB endpoint as `TIDB_HOST`.

## Install and run

Requires Python 3.10 or later and access to the existing TiDB database.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp -n .env.example .env
```

Set `TIDB_HOST`, `TIDB_PORT`, `TIDB_USER`, `TIDB_PASSWORD`, `TIDB_DB_NAME` (use `simple_db` for the existing table), and `TIDB_CA_PATH` in `.env` or export them in your environment. `TIDB_CA_PATH` must point to a readable PEM CA bundle that trusts the TiDB server certificate (for example, `/etc/ssl/certs/ca-certificates.crt` on many Linux systems). Existing environment variables take precedence over `.env`. Keep `.env` private.

```bash
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

In a second terminal, start the React interface (requires Node.js 20.19+ or 22.12+):

```bash
cd frontend
npm install
npm run dev
```

Open http://127.0.0.1:5173. The Vite development server proxies employee requests to FastAPI on port 8000. Both servers must be running; the TiDB credentials must be valid for employee data to load.

Open http://127.0.0.1:8000/docs to try each route using **Try it out**. Example requests (choose an unused ID):

```bash
curl -i -X POST http://127.0.0.1:8000/employees \
  -H 'Content-Type: application/json' \
  -d '{"employee_id": 101, "employee_name": "Ada Lovelace", "salary": 90000}'

curl 'http://127.0.0.1:8000/employees?limit=10&offset=0'

curl http://127.0.0.1:8000/employees/101

curl -X PATCH http://127.0.0.1:8000/employees/101 \
  -H 'Content-Type: application/json' \
  -d '{"salary": 95000}'

curl -i -X DELETE http://127.0.0.1:8000/employees/101
```

Names on writes must contain 1 to 50 characters. Salaries must be integers between 0 and 2147483647. IDs are client-supplied signed INT values and cannot be changed. PATCH requires at least one of `employee_name` or `salary`, and neither can be null on write. Existing null names or salaries can appear in responses. List results are ordered by ID; `limit` is 1 to 100 (default 100), and `offset` is non-negative (default 0).

## Optional primary key migration

The API requires `employee_id` to be the table's primary key. Check the existing schema and data before considering the migration:

```sql
SHOW CREATE TABLE simple_db.employee;
SELECT COUNT(*) AS null_ids FROM simple_db.employee WHERE employee_id IS NULL;
SELECT employee_id, COUNT(*) AS occurrences FROM simple_db.employee
GROUP BY employee_id HAVING COUNT(*) > 1;
```

If `employee_id` is already the sole primary key, do not run the migration. If another primary key exists, or the checks find NULL or duplicate IDs, stop and resolve those conditions separately without deleting existing rows. Back up the table and review the schema before manually running `migrations/add_employee_primary_key.sql` with a suitably privileged TiDB client. The migration adds a non-clustered primary key and is never run by the application.

## Deploy with Render and Vercel

Set `FRONTEND_ORIGINS` on the Render backend. Include every deployed or local frontend origin that must access the API, separated by commas:

```bash
FRONTEND_ORIGINS=http://localhost:5173,https://your-app.vercel.app
```

Redeploy Render after changing CORS configuration.

Set `VITE_API_URL` on the Vercel frontend:

```bash
VITE_API_URL=https://your-backend.onrender.com
```

Do not include a trailing slash. Redeploy Vercel after setting or changing the variable. This makes the browser call Render directly instead of treating `/employees` as a Vercel route.

## Tests

```bash
pip install pytest httpx
python -m pytest -q
```

The tests use an in-memory SQLite database and do not connect to TiDB.