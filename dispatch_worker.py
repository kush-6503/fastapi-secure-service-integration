"""One-shot outbox worker. Run on a schedule; do not expose as public endpoint."""
import asyncio
from common import Base,engine
from order_service import dispatch_pending
if __name__=='__main__':asyncio.run(dispatch_pending())
