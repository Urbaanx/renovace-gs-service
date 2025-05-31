# gs-service

This project provides a Dockerized Gaussian Splatting engine with RabbitMQ.

## How to Run

### 1. Install Docker on your OS

### 2. Clone Github repository and get into gs-service directory
```bash
git clone https://github.com/PZ-III/gs-service
cd gs-service
```

### 3. Create .env file with AZURE_STORAGE_CONNECTION_STRING, API_KEY, RABBITMQ_USER, RABBITMQ_PASSWORD and RABBITMQ_HOST

### 4. Open terminal in gs-service directory and run docker-compose
```bash
docker-compose up --build -d
```
### 5. For testing on Windows access containers through Docker Desktop
