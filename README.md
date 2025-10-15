# EarnApp Dashboard Capture
Automated EarnApp dashboard screenshotter powered by Playwright and FastAPI. Reuses a saved
session to grab the current balance without logging in again.

## Docker Setup

**1. Prepare on your machine**
- Clone the repository
- Create and activate a virtualenv
  ```bash
  cd app
  python -m venv .venv
  source .venv/bin/activate
  ```
- Install dependencies and Playwright
  ```bash
  pip install -r requirements.txt
  playwright install chromium
  ```
- Run `python capture_state.py` to log in and create `state/storage_state.json`
- Copy only `app/state/` (with `storage_state.json`) to the server where the API will run

**2. Deploy on the server**
- Place the copied `state/` folder in the same directory as `docker-compose.yml`
- Run `docker compose up -d` (the compose file mounts `/app/state` automatically)
- The API listens on port **8000**. Trigger captures with:
  ```bash
  curl -X POST \
    -H "X-API-Key: ${API_KEY:-changeme}" \
    http://localhost:8000/capture
  ```

## Console Usage
1. **Install dependencies**
   ```bash
   cd app
   python -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   playwright install chromium
   ```

2. **Generate the storage state (interactive)**
   ```bash
   python capture_state.py
   ```

3. **Capture the dashboard from the saved session**
   ```bash
   python capture_dashboard.py
   ```
   The script outputs the current balance as JSON and saves a cropped screenshot under
   `app/output/`.
