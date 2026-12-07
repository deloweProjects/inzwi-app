FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir fastapi "uvicorn[standard]" httpx python-dotenv "psycopg[binary,pool]>=3.2"
COPY inzwi_server ./inzwi_server
ENV INZWI_DB=/data/inzwi.db
VOLUME /data
EXPOSE 8787
# The port is $PORT when the host sets it (Render does), otherwise 8787.
CMD ["python", "-m", "inzwi_server"]
