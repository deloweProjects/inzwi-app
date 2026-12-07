FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir fastapi "uvicorn[standard]" httpx python-dotenv
COPY inzwi_server ./inzwi_server
ENV INZWI_DB=/data/inzwi.db
VOLUME /data
EXPOSE 8787
CMD ["python", "-m", "inzwi_server", "--port", "8787"]
