from starlette.datastructures import FormData
from starlette.formparsers import MultiPartException, MultiPartParser


class CompleteMultipartParser(MultiPartParser):
    def on_end(self) -> None:
        self.complete = True

    async def parse(self) -> FormData:
        self.complete = False
        form = await super().parse()
        if not self.complete:
            await form.close()
            raise MultiPartException("Incomplete multipart body.")
        return form
