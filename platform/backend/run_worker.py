"""RQ worker entrypoint: python run_worker.py (requires Redis; see README)."""
from app.run_worker import main

if __name__ == "__main__":
    main()
