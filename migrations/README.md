Generic single-database configuration.
# Financial Ledger API: Double-Entry Bookkeeping System

## 🚀 Project Setup and Running Instructions

The application is built using **FastAPI**, **SQLAlchemy**, and **PostgreSQL**, containerized via Docker Compose.

### Prerequisites
* **Docker & Docker Compose** (installed and running)
* **Postman** or a similar tool for API testing

### 1. Clone the Repository & Configure Environment
Set up your project environment (e.g., populate a `.env` file with POSTGRES credentials).

### 2. Build and Start Services
The `docker-compose.yml` uses volume mounts and the `--reload` command for dynamic testing.
```bash
docker-compose up --build -d