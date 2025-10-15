# Captura del Dashboard de EarnApp
Automatiza la captura del dashboard de EarnApp con Playwright y FastAPI. Reutiliza una sesión guardada para obtener el balance actual sin volver a iniciar sesión.

## Configuración con Docker

**1. Preparación en tu máquina**
- Clona el repositorio
- Crea y activa un entorno virtual
  ```bash
  cd app
  python -m venv .venv
  source .venv/bin/activate
  ```
- Instala dependencias y Playwright
  ```bash
  pip install -r requirements.txt
  playwright install chromium
  ```
- Ejecuta `python capture_state.py` para iniciar sesión y generar `state/storage_state.json`
- Copia la carpeta `app/state/` (que contiene `storage_state.json`) al servidor donde correrá la API

**2. Despliegue en el servidor**
- Ubica la carpeta `state/` en el mismo directorio donde tengas `docker-compose.yml`
- Ejecuta `docker compose up -d` (el compose monta `/app/state` automáticamente)
- El servicio queda expuesto en `http://localhost:8000`. Para disparar capturas:
  ```bash
  curl -X POST \
    -H "X-API-Key: ${API_KEY:-changeme}" \
    http://localhost:8000/capture
  ```

## Uso como app de consola
1. **Instalar dependencias**
   ```bash
   cd app
   python -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   playwright install chromium
   ```

2. **Guardar el estado de sesión (interactivo)**
   ```bash
   python capture_state.py
   ```

3. **Capturar el dashboard con la sesión guardada**
   ```bash
   python capture_dashboard.py
   ```
   El script devuelve un JSON con el balance actual y guarda una captura recortada en `app/output/`.
