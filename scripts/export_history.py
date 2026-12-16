from marketpilot.storage import Store
from marketpilot.config import DATA
Store().export()
print(DATA/'observations.parquet')
