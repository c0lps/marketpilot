from pathlib import Path
import os
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[2]
# Installed editable locally; allow explicit root for packaged deployment.
ROOT = Path(os.getenv('MARKETPILOT_ROOT', str(ROOT)))
LOCAL = dotenv_values(ROOT / '.env')
def setting(name, default=''):
    return os.environ.get(name, LOCAL.get(name) or default)
DATA = ROOT / 'data'
DATA.mkdir(exist_ok=True, parents=True)
VIBE_DIR = Path(setting('VIBE_DEPLOY_DIR') or DATA / 'Vibe-Trading').expanduser()
VIBE_URL = setting('VIBE_URL', 'http://127.0.0.1:8899').rstrip('/')
def llm_config():
    configured = setting('LLM_ENV_FILE')
    path = Path(configured).expanduser() if configured else None
    private = dotenv_values(path) if path and path.is_file() else {}
    # Never export the whole upstream environment.
    return {'key': setting('DEEPSEEK_API_KEY', private.get('DEEPSEEK_API_KEY') or ''),
            'base': setting('DEEPSEEK_BASE_URL', private.get('DEEPSEEK_BASE_URL') or 'https://api.deepseek.com/v1').rstrip('/'),
            'model': setting('DEEPSEEK_MODEL', 'deepseek-v4-pro')}
