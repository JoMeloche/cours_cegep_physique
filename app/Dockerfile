# Exam generator web app: interface + API + LaTeX in one container.
# Built from the repository root (see ../docker-compose.yml):  docker compose up -d
ARG REGISTRY=docker.io/library

FROM ${REGISTRY}/node:22-slim AS ui
WORKDIR /ui
COPY app/frontend/package.json app/frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY app/frontend/ ./
RUN npm run build

FROM ${REGISTRY}/python:3.12-slim
# LibreOffice turns the slides teachers upload (.pptx) into the PDF students get. WITH_LIBREOFFICE=0 makes a smaller
# image: teachers then upload the PDF themselves.
ARG WITH_LIBREOFFICE=1
# manim renders the video simulations (Simulations > Vidéo). WITH_MANIM=0 makes a smaller image: the interactive
# simulations (HTML) still work, the video mode says manim is missing.
ARG WITH_MANIM=1
ENV DEBIAN_FRONTEND=noninteractive PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    EXAM_APP_HOME=/data EXAMGEN_AUTH=1 EXAMGEN_SEED=/app/seed FORWARDED_ALLOW_IPS=127.0.0.1
RUN apt-get update && apt-get install -y --no-install-recommends \
      texlive-latex-base texlive-latex-recommended texlive-latex-extra texlive-lang-french \
      texlive-science texlive-pictures texlive-fonts-recommended lmodern poppler-utils \
    && if [ "$WITH_LIBREOFFICE" = "1" ]; then \
         apt-get install -y --no-install-recommends libreoffice-impress fonts-dejavu fonts-liberation2; fi \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY app/backend/ /app/
COPY --from=ui /ui/dist/ /app/examgen/static/
RUN pip install --no-cache-dir . \
    && if [ "$WITH_MANIM" = "1" ]; then \
         apt-get update && apt-get install -y --no-install-recommends ffmpeg libcairo2 libpango-1.0-0 libpangocairo-1.0-0 \
           dvisvgm build-essential pkg-config libcairo2-dev libpango1.0-dev \
         && pip install --no-cache-dir "manim>=0.18" \
         && apt-get purge -y build-essential pkg-config libcairo2-dev libpango1.0-dev && apt-get autoremove -y \
         && rm -rf /var/lib/apt/lists/*; fi
# Starter library: the question bank of this repository, copied into /data on first start.
COPY questions/ /app/seed/questions/
COPY figures/ /app/seed/figures/
COPY exams/ /app/seed/exams/
COPY calendars/ /app/seed/calendars/
COPY echeanciers/ /app/seed/echeanciers/
COPY labs/ /app/seed/labs/
COPY formulas/ /app/seed/formulas/
COPY plans_de_cours/ /app/seed/plans_de_cours/
COPY config.yaml /app/seed/config.yaml
COPY app/docker-entrypoint.sh /usr/local/bin/
RUN chmod +x /usr/local/bin/docker-entrypoint.sh \
    && useradd --system --home-dir /data --shell /usr/sbin/nologin examgen
VOLUME /data
EXPOSE 8765
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8765/api/health')"
ENTRYPOINT ["docker-entrypoint.sh"]
# One worker on purpose: login rate limits and the first-run setup code live in this process.
CMD ["uvicorn", "examgen.api:app", "--host", "0.0.0.0", "--port", "8765", "--workers", "1", \
     "--proxy-headers", "--no-server-header"]
