FROM python:3.11-slim
RUN apt-get update && apt-get install -y gnupg && pip install flask
WORKDIR /app
COPY app.py .
CMD ["python", "app.py"]