# Employee API

This API uses the existing `employee` table in TiDB. It does not create, migrate, or modify the schema on startup. The database user needs permission to select, insert, update, and delete rows. Connections verify the TiDB certificate and hostname using the system trust store by default. Set `TIDB_CA_PATH` to use a custom CA bundle. Use the actual TiDB endpoint as `TIDB_HOST`.

## Install and run

Requires Python 3.10 or later and access to the existing TiDB database.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp -n .env.example .env
```

Set `TIDB_HOST`, `TIDB_USER`, `TIDB_PASSWORD`, and `TIDB_DB_NAME` (use `simple_db` for the existing table) in `.env` or export them in your environment. `TIDB_PORT` defaults to `4000`. If set, `TIDB_CA_PATH` must point to a readable PEM CA bundle that trusts the TiDB server certificate. Set `EMPLOYEE_ADMIN_PASSWORD` to a unique, randomly generated password between 32 and 256 characters. Existing environment variables take precedence over `.env`. Keep `.env` private.

```bash
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

In a second terminal, start the React interface (requires Node.js 20.19+ or 22.12+):

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173 and sign in with `EMPLOYEE_ADMIN_PASSWORD`. The Vite development server proxies session and employee requests to FastAPI on port 8000. Both servers must be running and TiDB credentials must be valid for employee data to load.

Open http://localhost:8000/docs to view the API. To try authenticated requests locally, sign in and use the session cookie. Choose an unused employee ID for the example writes.

```bash
cookie_jar=$(mktemp)
python3 -c 'import getpass, json; print(json.dumps({"password": getpass.getpass()}))' | \
  curl -fsS -c "$cookie_jar" -H 'X-Employee-Request: 1' \
  -H 'Content-Type: application/json' --data-binary @- http://localhost:8000/session

curl -i -b "$cookie_jar" -H 'X-Employee-Request: 1' -X POST http://localhost:8000/employees \
  -H 'Content-Type: application/json' \
  -d '{"employee_id": 101, "employee_name": "Ada Lovelace", "salary": 90000}'

curl -b "$cookie_jar" 'http://localhost:8000/employees?limit=10&offset=0'

curl -b "$cookie_jar" http://localhost:8000/employees/101

curl -b "$cookie_jar" -H 'X-Employee-Request: 1' -X PATCH http://localhost:8000/employees/101 \
  -H 'Content-Type: application/json' \
  -d '{"salary": 95000}'

curl -i -b "$cookie_jar" -H 'X-Employee-Request: 1' -X DELETE http://localhost:8000/employees/101
curl -fsS -b "$cookie_jar" -H 'X-Employee-Request: 1' -X DELETE http://localhost:8000/session
rm -f "$cookie_jar"
```

Names on writes must contain 1 to 50 characters. Salaries must be integers between 0 and 2147483647. IDs are client-supplied signed INT values and cannot be changed. PATCH requires at least one of `employee_name` or `salary`, and neither can be null on write. Existing null names or salaries can appear in responses. List results are ordered by ID; `limit` is 1 to 100 (default 100), and `offset` is non-negative (default 0).

## Deploy

| Platform | Setting | Value |
| --- | --- | --- |
| Vercel | Framework preset | Vite |
| Vercel | Root directory | `frontend` |
| Vercel | Install command | `npm ci` |
| Vercel | Build command | `npm run build` |
| Vercel | Output directory | `dist` |
| Render | Service | Python web service from the repository root |
| Render | Build command | `pip install -r requirements.txt` |
| Render | Start command | `uvicorn app.main:app --host 0.0.0.0 --port $PORT` |
| Render | Health check path | `/healthz` |

Set the TiDB variables and `EMPLOYEE_ADMIN_PASSWORD` in Render's Environment settings. When using a custom CA bundle, upload it as a Render secret file and set `TIDB_CA_PATH` to its path under `/etc/secrets/`. `frontend/vercel.json` forwards the session and employee routes to the Render service. Update its destinations if the Render hostname changes. The frontend uses relative URLs and needs no `VITE_API_URL` variable. `/healthz` checks the API process. `/health` checks the database connection and returns HTTP 503 when the database is unavailable.

The initial sign-in setup supports one administrator. Sessions expire after one hour and are stored in the API process. Use one Render instance with one Uvicorn worker for this setup. A deploy or restart requires a fresh sign-in.

## Optional primary key migration

The API requires `employee_id` to be the table's primary key. Check the existing schema and data before considering the migration:

```sql
SHOW CREATE TABLE simple_db.employee;
SELECT COUNT(*) AS null_ids FROM simple_db.employee WHERE employee_id IS NULL;
SELECT employee_id, COUNT(*) AS occurrences FROM simple_db.employee
GROUP BY employee_id HAVING COUNT(*) > 1;
```

If `employee_id` is already the sole primary key, do not run the migration. If another primary key exists, or the checks find NULL or duplicate IDs, stop and resolve those conditions separately without deleting existing rows. Back up the table and review the schema before manually running `migrations/add_employee_primary_key.sql` with a suitably privileged TiDB client. The migration adds a non-clustered primary key and is never run by the application.

## Tests

```bash
pip install pytest httpx
python -m pytest -q
```

The tests use an in-memory SQLite database and do not connect to TiDB.
