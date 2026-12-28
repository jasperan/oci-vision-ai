# Keep runs in Oracle Database

With Oracle storage on, every `oci-vision analyze` and every studio run is saved to Oracle Database 26ai: the full report as JSON, plus one vector per feature for searching.

```bash
pip install -e ".[oracle]"
export OCI_VISION_ORACLE_PASSWORD='choose-one'
docker compose -f docker-compose.oracle.yml up -d

export OCI_VISION_ENABLE_ORACLE=1
export OCI_VISION_ORACLE_USER=system
oci-vision analyze restaurant_bill.jpg --demo
oci-vision search-runs "misal pav"
```

| Variable | Default |
| --- | --- |
| `OCI_VISION_ENABLE_ORACLE` | `0` |
| `OCI_VISION_ORACLE_USER`, `OCI_VISION_ORACLE_PASSWORD` | none; storage stays off without both |
| `OCI_VISION_ORACLE_HOST`, `OCI_VISION_ORACLE_PORT`, `OCI_VISION_ORACLE_SERVICE` | `localhost`, `1524`, `FREEPDB1` |
| `OCI_VISION_ORACLE_DSN` | built from the three above |

The port is 1524, not Oracle's usual 1521, so it does not collide with a database you already run.

## What the search can and cannot do

The vectors are 16-dimensional hashes of words, computed locally, with no embedding model to install. They find runs that share words with the query. They do not know that "puppy" and "dog" are related. To search by meaning, replace `embed_text` in `src/oci_vision/oracle/store.py` with a real embedding model and widen the `VECTOR(16, FLOAT32)` column in `schema.py`.

The integration tests need a running database: `OCI_VISION_RUN_ORACLE=1 uv run pytest -m oracle`.
