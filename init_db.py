"""Legacy explicit local fixture initialization. Prefer `alembic upgrade head`."""
from common import Base,engine
import vendor_service,order_service
if __name__=='__main__':
    Base.metadata.create_all(engine)
    print('Initialized local fixture tables; use Alembic for managed migrations')
