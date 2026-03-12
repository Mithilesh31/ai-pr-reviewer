"""
ModelTrainer — Generates 2000+ synthetic code samples and trains all models.
Run this once before starting the API:
  python -m utils.trainer
"""

import os, json, logging, random
import numpy as np
from sklearn.model_selection import train_test_split
from sklearn.metrics import classification_report

logger = logging.getLogger("trainer")
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

DATA_PATH = os.path.join(os.path.dirname(__file__), "..", "data", "training_data.json")

# ── Synthetic code templates ──────────────────────────────────────────────────

GOOD_TEMPLATES = [
    '''def calculate_average(numbers: list) -> float:
    """Return the arithmetic mean of a list of numbers."""
    if not numbers:
        raise ValueError("Cannot average an empty list.")
    return sum(numbers) / len(numbers)
''',
    '''import os

def get_database_url() -> str:
    """Retrieve DB URL from environment — never hardcode credentials."""
    url = os.getenv("DATABASE_URL")
    if not url:
        raise EnvironmentError("DATABASE_URL environment variable not set.")
    return url
''',
    '''def fetch_user(db, user_id: int) -> dict:
    """Fetch a single user safely using parameterized query."""
    try:
        row = db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if row is None:
            raise ValueError(f"User {user_id} not found.")
        return dict(row)
    except Exception as exc:
        logger.error("fetch_user failed: %s", exc)
        raise
''',
    '''from pathlib import Path

MAX_FILE_SIZE = 10 * 1024 * 1024   # 10 MB constant

def read_config(path: str) -> dict:
    """Read and validate a JSON config file."""
    config_path = Path(path).resolve()
    if not config_path.exists():
        raise FileNotFoundError(f"Config not found: {config_path}")
    if config_path.stat().st_size > MAX_FILE_SIZE:
        raise ValueError("Config file is too large.")
    with open(config_path) as f:
        return json.load(f)
''',
    '''import hashlib, secrets

def hash_password(password: str) -> str:
    """Hash a password with SHA-256 + salt. Use bcrypt in production."""
    salt = secrets.token_hex(16)
    hashed = hashlib.sha256((salt + password).encode()).hexdigest()
    return f"{salt}:{hashed}"

def verify_password(password: str, stored: str) -> bool:
    """Verify a hashed password."""
    salt, hashed = stored.split(":", 1)
    return hashlib.sha256((salt + password).encode()).hexdigest() == hashed
''',
    '''def process_items(items: list, transform_fn, filter_fn=None) -> list:
    """
    Apply transform to each item, optionally filtering first.
    
    Args:
        items: Input list.
        transform_fn: Callable applied to each item.
        filter_fn: Optional predicate; items failing it are skipped.
    
    Returns:
        List of transformed items.
    """
    if filter_fn:
        items = [i for i in items if filter_fn(i)]
    return [transform_fn(i) for i in items]
''',
    '''import subprocess

def run_command(cmd: list[str], timeout: int = 30) -> str:
    """Run a subprocess command safely (no shell=True)."""
    result = subprocess.run(
        cmd,
        shell=False,          # never shell=True with user input
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    if result.returncode != 0:
        raise RuntimeError(f"Command failed: {result.stderr}")
    return result.stdout.strip()
''',
    '''class DataValidator:
    """Validates incoming API request payloads."""

    REQUIRED_FIELDS = {"user_id", "action", "timestamp"}

    def validate(self, payload: dict) -> dict:
        """Raise ValueError with details if payload is invalid."""
        missing = self.REQUIRED_FIELDS - payload.keys()
        if missing:
            raise ValueError(f"Missing required fields: {missing}")
        if not isinstance(payload["user_id"], int):
            raise TypeError("user_id must be an integer.")
        return payload
''',
]

BAD_TEMPLATES = [
    '''def login(user, pwd):
    q = f"SELECT * FROM users WHERE username='{user}' AND password='{pwd}'"
    result = db.execute(q)
    return result
''',
    '''password = "admin123"
secret_key = "supersecretkey456"
api_token = "ghp_abc123def456xyz"

def connect():
    return db.connect(password=password)
''',
    '''def process(data):
    try:
        result = eval(data)
        return result
    except:
        pass
''',
    '''import os

def run(cmd):
    os.system(cmd)   # command injection if cmd comes from user

def dangerous(user_input):
    exec(user_input)
''',
    '''def f(a,b,c,d,e,f,g,h):
    x = a+b
    y = c+d
    z = e+f
    w = g+h
    if x > 0:
        if y > 0:
            if z > 0:
                if w > 0:
                    return x*y*z*w
    return -1
''',
    '''import yaml

def load_config(path):
    with open(path) as fh:
        return yaml.load(fh)  # insecure — should be safe_load
''',
    '''import pickle, hashlib

def save(obj, path):
    with open(path, "wb") as f:
        pickle.dump(obj, f)

def load(path):
    with open(path, "rb") as f:
        return pickle.loads(f.read())   # RCE risk on untrusted data

def hash_pw(pw):
    return hashlib.md5(pw.encode()).hexdigest()  # MD5 broken
''',
    '''def calculate(n):
    print("DEBUG n =", n)
    print("DEBUG entering calculate")
    result = 0
    for i in range(n):
        for j in range(n):
            for k in range(n):
                result += i * j * k
    print("DEBUG result =", result)
    return result
''',
    '''global counter
counter = 0

def increment():
    global counter
    counter += 1
    eval("counter + 1")
    exec("print(counter)")
''',
    '''def a(x,y,z):
    q = x+y+z
    w = x*y
    e = y*z
    r = x*z
    t = q+w+e+r
    return t

def b(x,y,z):
    q = x+y+z
    w = x*y
    e = y*z
    r = x*z
    t = q+w+e+r
    return t
''',
]


def _mutate(template: str, is_bad: bool) -> str:
    """Add slight variations to templates so the dataset has diversity."""
    variations_good = [
        "\n# Helper added for clarity\n",
        "\n    assert isinstance(result, (int, float)), 'type check'\n",
        "\n    logger.debug('operation complete')\n",
    ]
    variations_bad = [
        "\n    password2 = 'hunter2'\n",
        "\nexec(input())\n",
        "\n    os.system(user_cmd)\n",
    ]
    extra = random.choice(variations_bad if is_bad else variations_good)
    pos = random.randint(0, max(0, len(template) - 10))
    return template[:pos] + extra + template[pos:]


class ModelTrainer:

    def generate_synthetic_data(self, n_samples: int = 2000) -> list:
        """Generate n_samples labelled code examples."""
        random.seed(0)
        data = []

        for _ in range(n_samples // 2):
            tpl = random.choice(GOOD_TEMPLATES)
            code = _mutate(tpl, is_bad=False) if random.random() > 0.5 else tpl
            data.append({
                "code":           code,
                "has_bug":        False,
                "bug_type":       None,
                "security_risk":  False,
                "code_smells":    [],
                "quality_score":  random.randint(75, 100),
            })

        for _ in range(n_samples // 2):
            tpl = random.choice(BAD_TEMPLATES)
            code = _mutate(tpl, is_bad=True) if random.random() > 0.5 else tpl
            # Randomly decide which bad dimension this sample represents
            has_bug = random.random() > 0.3
            has_sec = random.random() > 0.4
            smells  = random.sample(
                ["long_function","global_variable","magic_number","missing_docstring"],
                k=random.randint(0, 3)
            )
            data.append({
                "code":           code,
                "has_bug":        has_bug,
                "bug_type":       "logic_error" if has_bug else None,
                "security_risk":  has_sec,
                "code_smells":    smells,
                "quality_score":  random.randint(10, 65),
            })

        random.shuffle(data)
        os.makedirs(os.path.dirname(DATA_PATH), exist_ok=True)
        with open(DATA_PATH, "w") as f:
            json.dump(data, f, indent=2)
        logger.info(f"Generated {len(data)} samples → {DATA_PATH}")
        return data

    def train_all_models(self):
        """Generate data, extract features, train and save all models."""
        from models.bug_detector      import BugDetector, extract_features
        from models.security_scanner  import SecurityScanner

        logger.info("=== Starting model training ===")

        # Load or generate data
        if os.path.exists(DATA_PATH):
            with open(DATA_PATH) as f:
                data = json.load(f)
            logger.info(f"Loaded {len(data)} existing samples.")
        else:
            data = self.generate_synthetic_data()

        codes     = [d["code"]          for d in data]
        bug_labels = [int(d["has_bug"]) for d in data]
        sec_labels = [int(d["security_risk"]) for d in data]

        logger.info("Extracting features …")
        X = np.array([extract_features(c) for c in codes])

        # ── Bug detector ──────────────────────────────────────────────────────
        logger.info("Training BugDetector …")
        X_tr, X_te, y_tr, y_te = train_test_split(X, bug_labels, test_size=0.2, random_state=42)
        bd = BugDetector()
        bd.train(X_tr, y_tr)
        preds = bd.model.predict(bd.scaler.transform(X_te))
        logger.info("BugDetector results:\n" + classification_report(y_te, preds))

        # ── Security scanner ──────────────────────────────────────────────────
        logger.info("Training SecurityScanner …")
        X_tr, X_te, y_tr, y_te = train_test_split(X, sec_labels, test_size=0.2, random_state=42)
        ss = SecurityScanner()
        ss.train(X_tr, y_tr)
        preds = ss.model.predict(ss.scaler.transform(X_te))
        logger.info("SecurityScanner results:\n" + classification_report(y_te, preds))

        logger.info("=== Training complete. Models saved to backend/models/saved/ ===")


if __name__ == "__main__":
    ModelTrainer().train_all_models()
