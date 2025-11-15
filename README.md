# SmartMerge

## Overview

Web application designed to process, analyze, and reorder scanned documents from a ZIP archive. It leverages AI to recognize text and determine the correct sequence of pages, even when they are jumbled. The application provides a user-friendly interface to upload a ZIP file, monitor the analysis progress in real-time, manually adjust the document order, and finally, download the assembled document as a PDF and a TXT file.

The backend is built with Python and Flask, handling file uploads, processing pipelines, and communication with AI models. The application is containerized using Docker for easy deployment and scalability.

## Tech Stack

- **Backend:** Python, Flask
- **AI / Machine Learning:** PaddleOCR, OpenRouter API 
- **Frontend:** HTML, CSS, JavaScript
- **Containerization:** Docker, Docker Compose

## Getting Started

Follow these instructions to get a copy of the project up and running on your local machine for development and testing purposes.

### Prerequisites

- Docker and Docker Compose installed on your system.
- An `OPENROUTER_API_KEY` from [OpenRouter](https://openrouter.ai/)

### Installation and Launch

1.  **Clone the repository:**
    ```sh
    git clone https://github.com/MRuslanR/SmartMerge.git
    cd SmartMerge
    ```

2.  **Environment Configuration:**
    The `OPENROUTER_API_KEY` is set within the `Dockerfile`. You should replace the placeholder key with your actual API key.

    ```dockerfile
    ENV OPENROUTER_API_KEY="your-real-api-key"
    ```

3.  **Build and run the application using Docker Compose:**
    This command will build the Docker image and start the application container.
    ```sh
    docker-compose up --build
    ```

4.  **Access the application:**
    Once the container is running, the application will be accessible at:
    [http://localhost:5002](http://localhost:5002)

<img width="1669" height="852" alt="image" src="https://github.com/user-attachments/assets/435b0651-cd14-46c0-a940-0e4ee4036e97" />

