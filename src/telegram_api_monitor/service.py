from .database import save_check
from .monitor import CheckResult, check_endpoint


async def monitor_endpoint(url: str) -> CheckResult:
    result = await check_endpoint(url)
    save_check(result)
    return result
