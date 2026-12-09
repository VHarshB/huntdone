FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PLAYWRIGHT_BROWSERS_PATH=/opt/pw
WORKDIR /app
COPY requirements.txt requirements-production.txt ./
RUN pip install --no-cache-dir -r requirements-production.txt && python -m playwright install --with-deps chromium && chmod -R a+rX /opt/pw && useradd -m -u 10001 hd && mkdir /data && chown hd:hd /data
COPY --chown=hd:hd huntdone ./huntdone
COPY --chown=hd:hd web ./web
USER hd
ENV HD_DATA=/data
EXPOSE 8000
CMD ["python","-m","uvicorn","huntdone.server:app","--host","0.0.0.0","--port","8000","--proxy-headers","--forwarded-allow-ips","127.0.0.1"]
