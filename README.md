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

A. How I Implemented the Double-Entry Bookkeeping Model

I built the system around the principle that money doesn't appear or disappear; it only moves.



The Source of Truth: The entire history is locked in the immutable LedgerEntry table. This table is append-only, ensuring that past financial events can never be altered—the perfect audit trail.

Balancing Transfers: For internal transfers (POST /transfers), every single operation generates a perfectly balanced pair under one Transaction ID: a DEBIT (taking money out) for the source account and a CREDIT (putting money in) for the destination account. The net effect on the system's total balance is zero.

Balancing External Operations: For one-sided operations like Deposits and Withdrawals, I use a dedicated System Clearing Account (0000...0000). For example, a withdrawal is balanced by recording a DEBIT from the user and a corresponding CREDIT to the System Clearing Account, maintaining ledger balance across the entire system.

B. My Strategy for Ensuring ACID Properties for All Financial Transactions

For a banking system, data integrity is everything. My strategy was to guarantee that every financial action is truly "All or Nothing":



Atomic Scope: Every dollar move (whether deposit, transfer, or withdrawal) is entirely contained within a single SQLAlchemy database transaction session. All required writes—creating the Transaction record and inserting the one or two LedgerEntry records—must succeed together.

Consistency and Rollback: I rely on a robust try...except block. If a database error occurs, or if a business rule is violated (like the overdraft check), the application raises an exception. This immediately triggers db.rollback(), erasing every single change made during that session, ensuring the database is left in a valid, consistent state as if the transaction never happened.

C. The Rationale Behind My Choice of Transaction Isolation Level

The biggest threat to a financial ledger is concurrent access—two people trying to withdraw the last $100 simultaneously. To handle this, I didn't rely solely on the database's default settings.



Explicit Pessimistic Locking: Within the critical code path of POST /transfers and POST /withdrawals, I execute the database query using SELECT FOR UPDATE on the source account's row.

Rationale: This command acquires an exclusive lock the moment the API fetches the account. This lock prevents any other transaction from reading or modifying that account's data until the current transaction commits or rolls back. This directly and robustly addresses the Isolation requirement, making it impossible for race conditions to lead to an overdraft.

D. How Balance Calculations Are Performed and Negative Balances Are Prevented

I treat the transaction history (the ledger) as the absolute truth, meaning the balance is always derived, never stored.



Balance Calculation: The current balance is not stored in the Account table. Instead, it's calculated on-demand by the dedicated calculate_current_balance function. This function runs a simple SUM aggregation on all associated LedgerEntry records, where CREDITs are positive and DEBITs are negative. This reliance on the immutable ledger guarantees the balance is always consistent and auditable.

Negative Balance Prevention (Overdraft Protection):

The source account is locked using SELECT FOR UPDATE.

The current balance is calculated.

A strict check (if current_balance < requested_amount:) is performed.

If the check fails, the API returns a 422 Unprocessable Entity error, triggering the necessary atomic rollback to prevent the balance from ever dropping below zero.

