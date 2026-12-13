import os

# Never let a developer's own .env (VIN, port, roles) leak into tests.
os.environ["AUDI_SERVICE_ENV"] = os.path.join(os.path.dirname(__file__), "no-such.env")
for k in [k for k in os.environ if k.startswith("AUDI_SERVICE_") and k != "AUDI_SERVICE_ENV"]:
    del os.environ[k]
