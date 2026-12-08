# Usman Dairy Farm (Tayyaba Yaseen, SAP 70186520) — port 5005
FROM python:3.12-slim


WORKDIR /app

COPY requirements.txt .
# Dependencies install OFFLINE from a vendored wheelhouse (vendor/*.whl),
# built on the host with `python3 -m pip wheel -w vendor -r requirements.txt`.
# Why offline: this VM cannot give build containers a network — dockerd
# runs --bridge=none (the VM has no NET_ADMIN, so no bridge and no
# --network host), so pip inside a build cannot reach PyPI. The wheelhouse
# is built by the Jenkins Test stage (and by hand before `docker build`);
# it is git-ignored and never committed. Same packages, same versions —
# only the download step moves out of the image build.
COPY vendor/ /tmp/vendor/
RUN pip install --no-cache-dir --no-index --find-links=/tmp/vendor -r requirements.txt

COPY app.py schema.sql seed.py README.md ./
COPY templates/ ./templates/
COPY static/ ./static/

# DB bootstrap: the app only creates its tables when run as
# `python3 app.py` (init_db() lives under `if __name__ == "__main__"`),
# and gunicorn never triggers that path. So the DB is seeded at build
# time with the exact manual step from the README / EC2 deploy
# (`python3 seed.py`, which deletes dairyfarm.db and rebuilds it from
# schema.sql with the demo data). Without this the container would start
# with no tables and every query would fail with "no such table".
# The .db file itself is NOT copied in (it is git-ignored); seed.py
# recreates it. The session secret key is likewise not copied — the app
# auto-generates instance/secret.key on first start if none exists.
RUN python3 seed.py

EXPOSE 5005
ENV PYTHONUNBUFFERED=1
CMD ["gunicorn", "--bind", "0.0.0.0:5005", "--workers", "1", "app:app"]
