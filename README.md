# gs-service

This project provides a Dockerized Gaussian Splatting engine with Flask API.

## How to Run

### 1. Install Docker on your OS

### 2. Clone Github repository and get into gs-service directory
```bash
git clone https://github.com/PZ-III/gs-service
cd gs-service
```

### 3. Build the Docker Image
```bash
docker build -t gs-service .
```
### 4. Create a Docker volume to store data outside the container:
```bash
docker volume create gs-service-data
```
### 5. Run the Container with the volume and GPU support:
```bash
docker run -it --gpus all -p 8888:8888 -p 5000:5000 -v gs-service-data:/root/gs-engine gs-service
```
### 6. Open Jupyter Notebook using URL given in the terminal