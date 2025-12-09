import os
import uuid
from decimal import Decimal
from typing import Iterator
# 🛑 NEW: Required for the Audit Trail Pydantic model
from datetime import datetime 

from fastapi import FastAPI, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import create_engine, Column, String, TIMESTAMP, Numeric, text, ForeignKey, CheckConstraint, func, case
from sqlalchemy.orm import sessionmaker, Session
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.dialects.postgresql import UUID

# 🛑 NEW: System Account ID for Double-Entry Withdrawals 🛑
SYSTEM_CLEARING_ACCOUNT_ID = uuid.UUID("00000000-0000-0000-0000-000000000000")


# --- STEP 2: ORM Models (SQLAlchemy) ---
# Base class for declarative class definitions
Base = declarative_base()

class Account(Base):
    """SQLAlchemy ORM Model for the 'account' table."""
    __tablename__ = 'account'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(String, nullable=False)
    account_type = Column(String, nullable=False)
    currency = Column(String(3), nullable=False)
    status = Column(String, nullable=False, default='ACTIVE')
    created_at = Column(TIMESTAMP, nullable=False, server_default=text('NOW()'))

class Transaction(Base):
    """SQLAlchemy ORM Model for the 'transaction' table."""
    __tablename__ = 'transaction'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    type = Column(String, nullable=False)
    source_account_id = Column(UUID(as_uuid=True), ForeignKey('account.id'))
    destination_account_id = Column(UUID(as_uuid=True), ForeignKey('account.id'))
    amount = Column(Numeric(19, 4), nullable=False) 
    status = Column(String, nullable=False, default='PENDING')
    description = Column(String, nullable=True) 
    created_at = Column(TIMESTAMP, nullable=False, server_default=text('NOW()'))

    __table_args__ = (
        CheckConstraint('amount > 0', name='positive_transaction_amount_check'),
    )

class LedgerEntry(Base):
    """SQLAlchemy ORM Model for the 'ledger_entry' table."""
    __tablename__ = 'ledger_entry'
    id = Column(Numeric, primary_key=True, autoincrement=True) 
    transaction_id = Column(UUID(as_uuid=True), ForeignKey('transaction.id'), nullable=False)
    account_id = Column(UUID(as_uuid=True), ForeignKey('account.id'), nullable=False)
    entry_type = Column(String, nullable=False) 
    amount = Column(Numeric(19, 4), nullable=False)
    timestamp = Column(TIMESTAMP, nullable=False, server_default=text('NOW()'))

    __table_args__ = (
        CheckConstraint(entry_type.in_(['DEBIT', 'CREDIT']), name='valid_entry_type_check'),
        CheckConstraint('amount > 0', name='positive_ledger_amount_check'),
    )


# --- STEP 2: Pydantic Schemas (Input/Output) ---
class AccountCreate(BaseModel):
    """Input model for POST /accounts."""
    user_id: str = Field(..., example="user_123")
    account_type: str = Field(..., example="CHECKING")
    currency: str = Field(..., example="USD")

class AccountResponse(BaseModel):
    """Output model for account retrieval."""
    id: uuid.UUID
    user_id: str
    account_type: str
    currency: str
    status: str
    balance: Decimal = Field(..., description="Calculated balance from ledger entries.")

    class Config:
        from_attributes = True

# --- STEP 6: Deposit Pydantic Schema ---
class DepositRequest(BaseModel):
    account_id: uuid.UUID = Field(..., description="The ID of the account to deposit into.")
    amount: Decimal = Field(..., gt=Decimal("0.00"), description="Amount to deposit (must be positive).")
    description: str = Field(..., description="Description of the deposit.")


# --- STEP 7 Transfer Pydantic Schema ---
class TransferRequest(BaseModel):
    source_account_id: uuid.UUID
    destination_account_id: uuid.UUID
    amount: Decimal = Field(..., gt=Decimal("0.00"), description="Amount to transfer (must be positive).")
    description: str

# 🛑 NEW: STEP 8 Withdrawal Pydantic Schema 🛑
class WithdrawalRequest(BaseModel):
    account_id: uuid.UUID
    amount: Decimal = Field(..., gt=Decimal("0.00"), description="Amount to withdraw (must be positive).")
    description: str

# 🛑 NEW: STEP 9 Ledger Audit Response Schema 🛑
class LedgerEntryResponse(BaseModel):
    transaction_id: uuid.UUID
    entry_type: str 
    amount: Decimal
    timestamp: datetime
    
    class Config:
        from_attributes = True


# ----------------------------------------------------
# 1. Configuration 
DATABASE_URL = (
    f"postgresql://{os.getenv('POSTGRES_USER')}:{os.getenv('POSTGRES_PASSWORD')}"
    f"@{os.getenv('POSTGRES_HOST')}:{os.getenv('POSTGRES_PORT')}/{os.getenv('POSTGRES_DB')}"
)

# 2. Database Engine Setup
engine = create_engine(DATABASE_URL, echo=False)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# Dependency to get the database session
def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

app = FastAPI(title="Financial Ledger API")

@app.get("/")
def read_root():
    return {"status": "ok", "message": "Ledger API is running"}


# --- PHASE 2, STEP 4: BALANCE CALCULATION LOGIC (Corrected) ---
def calculate_current_balance(db: Session, account_id: uuid.UUID) -> Decimal:
    """
    Calculates the current balance of an account by summing all signed ledger entries.
    Credit entries are positive, Debit entries are negative.
    """
    
    # 1. Define the signed amount expression
    signed_amount_column = case(
        (LedgerEntry.entry_type == 'CREDIT', LedgerEntry.amount),
        (LedgerEntry.entry_type == 'DEBIT', -LedgerEntry.amount),
        else_=Decimal(0)
    ).label('signed_amount')

    # 2. Execute the query: Sum the signed amounts
    balance_result = db.query(func.sum(signed_amount_column)).filter(
        LedgerEntry.account_id == account_id
    ).scalar() 

    # 3. Return the result (return 0 if no entries are found)
    return balance_result if balance_result is not None else Decimal("0.00")


# --- PHASE 2, STEP 5: GET /accounts/{account_id} ---
@app.get("/accounts/{account_id}", response_model=AccountResponse)
def get_account_details(account_id: uuid.UUID, db: Session = Depends(get_db)):
    """
    Retrieves account details and the calculated current balance from the ledger.
    """
    # 1. Fetch Account Metadata
    db_account = db.query(Account).filter(Account.id == account_id).first()
    
    if db_account is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Account not found")

    # 2. Calculate Balance
    current_balance = calculate_current_balance(db, account_id)
    
    # 3. Return combined response
    return AccountResponse(
        id=db_account.id,
        user_id=db_account.user_id,
        account_type=db_account.account_type,
        currency=db_account.currency,
        status=db_account.status,
        balance=current_balance
    )


# --- PHASE 2, STEP 3: POST /accounts endpoint ---
@app.post("/accounts", response_model=AccountResponse, status_code=201)
def create_account(account_in: AccountCreate, db: Session = Depends(get_db)):
    """Creates a new financial account and initializes its ledger state."""
    
    # 1. Create the SQLAlchemy model instance
    db_account = Account(
        id=uuid.uuid4(), 
        user_id=account_in.user_id,
        account_type=account_in.account_type,
        currency=account_in.currency,
        status='ACTIVE'
    )
    
    # 2. Add and commit the new account record to the database
    db.add(db_account)
    db.commit()
    db.refresh(db_account)
    
    # 3. Return the response using the Pydantic model
    return AccountResponse(
        id=db_account.id,
        user_id=db_account.user_id,
        account_type=db_account.account_type,
        currency=db_account.currency,
        status=db_account.status,
        balance=Decimal("0.00") 
    )

# --- STEP 6: Deposit API Endpoint (Placed OUTSIDE the class) ---
@app.post("/deposits", status_code=status.HTTP_201_CREATED)
def deposit_funds(request: DepositRequest, db: Session = Depends(get_db)):
    # ... (existing deposit logic) ...
    # This logic remains unchanged.
    
    # 1. Input Validation
    if request.amount <= Decimal("0.00"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Amount must be positive.")

    # Check Account Existence and Status
    account = db.query(Account).filter(Account.id == request.account_id).first()
    if not account or account.status != 'ACTIVE':
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Destination account not found or inactive.")
        
    # --- START ATOMIC TRANSACTION SCOPE ---
    try:
        # A. Create the core Transaction record (Status: PENDING)
        new_transaction = Transaction(
            id=uuid.uuid4(),
            type='DEPOSIT',
            destination_account_id=request.account_id,
            amount=request.amount,
            status='PENDING',
            description=request.description
        )
        db.add(new_transaction)
        db.flush()

        # B. Create the Ledger Entry (CREDIT)
        credit_entry = LedgerEntry(
            transaction_id=new_transaction.id,
            account_id=request.account_id,
            entry_type='CREDIT',
            amount=request.amount
        )
        db.add(credit_entry)

        # C. Update Transaction Status and Commit
        new_transaction.status = 'COMPLETED'
        db.commit()

    except Exception as e:
        # D. Handle Rollback
        db.rollback()
        print(f"Deposit failed and rolled back: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Transaction failed due to an internal error."
        )

    return {"message": "Deposit completed successfully", "transaction_id": new_transaction.id}


# --- PHASE 3, STEP 7: POST /transfers endpoint ---
@app.post("/transfers", status_code=status.HTTP_201_CREATED)
def transfer_funds(request: TransferRequest, db: Session = Depends(get_db)):
    # ... (existing transfer logic) ...
    # This logic remains unchanged.
    
    amount = request.amount
    
    if request.source_account_id == request.destination_account_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot transfer to the same account.")
    
    # --- START ATOMIC TRANSACTION SCOPE ---
    try:
        # A. Acquire Locks and Fetch Accounts (Isolation)
        source_account = db.query(Account).filter(Account.id == request.source_account_id).with_for_update().first()
        destination_account = db.query(Account).filter(Account.id == request.destination_account_id).first()

        # Input and Existence Checks
        if not source_account or source_account.status != 'ACTIVE':
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Source account not found or inactive.")
        if not destination_account or destination_account.status != 'ACTIVE':
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Destination account not found or inactive.")
        if source_account.currency != destination_account.currency:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Currency mismatch.")

        # B. Create core Transaction record (Status: PENDING)
        new_transaction = Transaction(
            id=uuid.uuid4(),
            type='TRANSFER',
            source_account_id=request.source_account_id,
            destination_account_id=request.destination_account_id,
            amount=amount,
            status='PENDING',
            description=request.description
        )
        db.add(new_transaction)
        db.flush() 

        # C. Balance Integrity Check (Consistency/Overdraft Prevention)
        current_balance = calculate_current_balance(db, request.source_account_id)
        if current_balance < amount:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, 
                detail="Insufficient funds in the source account."
            )
        
        # D. Double-Entry: 1. DEBIT (Decrease Source Balance)
        debit_entry = LedgerEntry(
            transaction_id=new_transaction.id,
            account_id=request.source_account_id,
            entry_type='DEBIT',
            amount=amount
        )
        db.add(debit_entry)

        # E. Double-Entry: 2. CREDIT (Increase Destination Balance)
        credit_entry = LedgerEntry(
            transaction_id=new_transaction.id,
            account_id=request.destination_account_id,
            entry_type='CREDIT',
            amount=amount
        )
        db.add(credit_entry)

        # F. Finalize and Commit (Atomicity)
        new_transaction.status = 'COMPLETED'
        db.commit()

    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        print(f"Transfer failed: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Transaction failed due to internal error and was rolled back."
        )

    return {"message": "Transfer completed successfully", "transaction_id": new_transaction.id}


# 🛑 NEW: PHASE 3, STEP 8: POST /withdrawals endpoint 🛑
@app.post("/withdrawals", status_code=status.HTTP_201_CREATED)
def withdraw_funds(request: WithdrawalRequest, db: Session = Depends(get_db)):
    """
    Executes a withdrawal: Debit from the user account and Credit to the 
    System Clearing Account (Double-Entry). Enforces overdraft prevention.
    """
    amount = request.amount
    
    if amount <= Decimal("0.00"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Amount must be positive.")

    # --- START ATOMIC TRANSACTION SCOPE ---
    try:
        # A. Acquire Lock and Fetch Source Account
        source_account = db.query(Account).filter(Account.id == request.account_id).with_for_update().first()
        
        if not source_account or source_account.status != 'ACTIVE':
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Source account not found or inactive.")

        # B. Balance Integrity Check (Consistency/Overdraft Prevention)
        current_balance = calculate_current_balance(db, request.account_id)
        if current_balance < amount:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, 
                detail="Insufficient funds for withdrawal."
            )
        
        # C. Create core Transaction record
        new_transaction = Transaction(
            id=uuid.uuid4(),
            type='WITHDRAWAL',
            source_account_id=request.account_id,
            destination_account_id=SYSTEM_CLEARING_ACCOUNT_ID, # Destination is the System Account
            amount=amount,
            status='PENDING',
            description=request.description
        )
        db.add(new_transaction)
        db.flush() 

        # D. Double-Entry: 1. DEBIT (Decrease Source Balance)
        debit_entry = LedgerEntry(
            transaction_id=new_transaction.id,
            account_id=request.account_id,
            entry_type='DEBIT',
            amount=amount
        )
        db.add(debit_entry)

        # E. Double-Entry: 2. CREDIT (Increase System Balance)
        credit_entry = LedgerEntry(
            transaction_id=new_transaction.id,
            account_id=SYSTEM_CLEARING_ACCOUNT_ID,
            entry_type='CREDIT',
            amount=amount
        )
        db.add(credit_entry)

        # F. Finalize and Commit
        new_transaction.status = 'COMPLETED'
        db.commit()

    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        print(f"Withdrawal failed: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Transaction failed due to internal error and was rolled back."
        )

    return {"message": "Withdrawal completed successfully", "transaction_id": new_transaction.id}


# 🛑 NEW: PHASE 3, STEP 9: GET /accounts/{account_id}/ledger endpoint 🛑
@app.get("/accounts/{account_id}/ledger", response_model=list[LedgerEntryResponse])
def get_account_ledger(account_id: uuid.UUID, db: Session = Depends(get_db)):
    """
    Retrieves the full, immutable ledger history for a given account, 
    ordered chronologically.
    """
    db_account = db.query(Account).filter(Account.id == account_id).first()
    if db_account is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Account not found")

    # Fetch all ledger entries associated with the account, ordered by timestamp
    ledger_entries = db.query(LedgerEntry).filter(
        LedgerEntry.account_id == account_id
    ).order_by(LedgerEntry.timestamp.asc()).all()

    return ledger_entries