FROM python:3.13-slim
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY totem_server ./totem_server
EXPOSE 8000
CMD ["uvicorn", "totem_server.app:app", "--host", "0.0.0.0", "--port", "8000"]
