# gs-service

This project provides a Dockerized Gaussian Splatting engine with Flask API.

## How to Run

### 1. Clone Github repository and get into gs-service directory
```bash
git clone https://github.com/PZ-III/gs-service
cd gs-service
```

### 2. Build the Docker Image
```bash
docker build -t gs-service .
```
### 3. Create a Docker volume to store data outside the container:
```bash
docker volume create gs-service-data
```
### 4. Run the Container with the volume and GPU support:
```bash
docker run -it --gpus all -p 8888:8888 -p 5000:5000 -v gs-service-data:/root/gs-engine gs-service
```
### 5. Open Jupyter Notebook using URL given in the terminal