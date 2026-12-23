import os, sys, tempfile
os.environ.setdefault("DATABASE_URL", f"sqlite:///{tempfile.mkdtemp()}/test.db"); os.environ["APP_SECRET"] = "test-secret-that-is-long-enough-for-tests"
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
