from sqlalchemy import Column, String, TIMESTAMP, Numeric, ForeignKey, CheckConstraint, text
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import relationship
from sqlalchemy.dialects.postgresql import UUID
import uuid

# Re-declare Base if you put this in a separate file
Base = declarative_base() 
# You'll need to run your migrations (Alembic) to create the schema, 
# this ORM definition is for Python interaction only.

class Account(Base):
    __tablename__ = 'account'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(String, nullable=False)
    account_type = Column(String, nullable=False)
    currency = Column(String(3), nullable=False)
    status = Column(String, nullable=False, default='ACTIVE')
    created_at = Column(TIMESTAMP, nullable=False, server_default=text('NOW()'))

class Transaction(Base):
    __tablename__ = 'transaction'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    type = Column(String, nullable=False)
    source_account_id = Column(UUID(as_uuid=True), ForeignKey('account.id'))
    destination_account_id = Column(UUID(as_uuid=True), ForeignKey('account.id'))
    amount = Column(Numeric(19, 4), nullable=False)
    status = Column(String, nullable=False, default='PENDING')
    created_at = Column(TIMESTAMP, nullable=False, server_default=text('NOW()'))

    __table_args__ = (
        CheckConstraint(amount > 0, name='positive_transaction_amount'),
    )

class LedgerEntry(Base):
    __tablename__ = 'ledger_entry'
    id = Column(Numeric, primary_key=True, autoincrement=True) # Using Numeric/BIGINT for auto-increment PK
    transaction_id = Column(UUID(as_uuid=True), ForeignKey('transaction.id'), nullable=False)
    account_id = Column(UUID(as_uuid=True), ForeignKey('account.id'), nullable=False)
    entry_type = Column(String, nullable=False) # 'DEBIT' or 'CREDIT'
    amount = Column(Numeric(19, 4), nullable=False)
    timestamp = Column(TIMESTAMP, nullable=False, server_default=text('NOW()'))

    __table_args__ = (
        CheckConstraint(entry_type.in_(['DEBIT', 'CREDIT']), name='valid_entry_type'),
        CheckConstraint(amount > 0, name='positive_ledger_amount'),
    )