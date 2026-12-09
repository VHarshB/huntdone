import os,time,logging
from .store import Store
from .scheduler import tick
from .security import validate_config

def main():
    logging.basicConfig(level=logging.INFO);validate_config(os.getenv('HD_ORIGIN','http://127.0.0.1:8000'));store=Store(os.getenv('HD_DATA','var'));last=0
    while True:
        try:
            if time.monotonic()-last>=30:tick(store);last=time.monotonic()
            if not store.work_once():time.sleep(1)
        except Exception:logging.exception('Worker iteration failed');time.sleep(5)
if __name__=='__main__':main()
