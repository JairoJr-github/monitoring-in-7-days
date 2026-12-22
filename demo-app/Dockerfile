FROM python:3.12-slim
WORKDIR /app
RUN pip install --no-cache-dir "psycopg[binary]==3.2.3" prometheus-client==0.21.1
COPY app.py .
USER nobody
EXPOSE 8000
CMD ["python", "-u", "app.py"]
