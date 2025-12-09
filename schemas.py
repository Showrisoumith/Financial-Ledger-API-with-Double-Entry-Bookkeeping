from pydantic import BaseModel, Field
from typing import Optional
from decimal import Decimal # Crucial for precision!

# Input model for creating a new account
class AccountCreate(BaseModel):
    user_id: str = Field(..., example="user_456")
    account_type: str = Field(..., example="CHECKING")
    currency: str = Field(..., example="USD")

# Output model for retrieving account data
class AccountResponse(BaseModel):
    id: uuid.UUID
    user_id: str
    account_type: str
    currency: str
    status: str
    balance: Decimal = Field(..., description="Calculated balance from ledger entries.")

    class Config:
        orm_mode = True # Enables conversion from SQLAlchemy model