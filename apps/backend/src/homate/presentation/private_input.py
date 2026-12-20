"""Do not echo PINs or credentials in request validation responses."""
from fastapi import HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute

class PrivateInputRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()
        async def safe_handler(request):
            try: return await handler(request)
            except RequestValidationError:
                raise HTTPException(422,'Dữ liệu không hợp lệ. Kiểm tra các trường; PIN phải gồm 4 chữ số.') from None
        return safe_handler
