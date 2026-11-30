"""동네 도서관 대출 API (메모리 저장)."""
from datetime import datetime, timezone
from itertools import count
from typing import Optional

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException as StarletteHTTPException

MAX_LOANS_PER_MEMBER = 3

app = FastAPI(title="동네 도서관 대출 API")


# ---------- 에러: 모든 에러는 {"code", "message"} ----------
class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str):
        self.status, self.code, self.message = status, code, message


def _err(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"code": code, "message": message})


@app.exception_handler(ApiError)
async def api_error_handler(_: Request, exc: ApiError):
    return _err(exc.status, exc.code, exc.message)


@app.exception_handler(RequestValidationError)
async def validation_error_handler(_: Request, exc: RequestValidationError):
    first = exc.errors()[0] if exc.errors() else {}
    loc = ".".join(str(p) for p in first.get("loc", []))
    return _err(422, "VALIDATION_ERROR", f"{loc}: {first.get('msg', 'invalid request')}")


@app.exception_handler(StarletteHTTPException)
async def http_error_handler(_: Request, exc: StarletteHTTPException):
    codes = {404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED"}
    return _err(exc.status_code, codes.get(exc.status_code, "HTTP_ERROR"), str(exc.detail))


# ---------- 스키마 ----------
class BookIn(BaseModel):
    title: str = Field(min_length=1)
    author: str = Field(min_length=1)


class Book(BaseModel):
    id: int
    title: str
    author: str
    available: bool


class LoanIn(BaseModel):
    book_id: int
    member_name: str = Field(min_length=1)


class Loan(BaseModel):
    id: int
    book_id: int
    member_name: str
    loaned_at: datetime
    returned_at: Optional[datetime] = None


# ---------- 메모리 저장소 ----------
class Store:
    def __init__(self):
        self.reset()

    def reset(self):
        self.books: dict[int, dict] = {}
        self.loans: dict[int, dict] = {}
        self._book_ids = count(1)
        self._loan_ids = count(1)

    def active_loan_for_book(self, book_id: int) -> Optional[dict]:
        return next(
            (l for l in self.loans.values() if l["book_id"] == book_id and l["returned_at"] is None),
            None,
        )

    def active_loans_of(self, member_name: str) -> list[dict]:
        return [
            l for l in self.loans.values()
            if l["member_name"] == member_name and l["returned_at"] is None
        ]


store = Store()


def _book_out(b: dict) -> Book:
    return Book(**b, available=store.active_loan_for_book(b["id"]) is None)


# ---------- API ----------
@app.post("/books", response_model=Book, status_code=201)
def create_book(body: BookIn):
    book = {"id": next(store._book_ids), "title": body.title, "author": body.author}
    store.books[book["id"]] = book
    return _book_out(book)


@app.get("/books", response_model=list[Book])
def list_books(available: Optional[bool] = None):
    books = [_book_out(b) for b in store.books.values()]
    if available is not None:
        books = [b for b in books if b.available == available]
    return books


@app.post("/loans", response_model=Loan, status_code=201)
def create_loan(body: LoanIn):
    if body.book_id not in store.books:  # R1
        raise ApiError(404, "BOOK_NOT_FOUND", f"책을 찾을 수 없습니다: {body.book_id}")
    if store.active_loan_for_book(body.book_id):  # R2
        raise ApiError(409, "BOOK_ON_LOAN", f"이미 대출 중인 책입니다: {body.book_id}")
    if len(store.active_loans_of(body.member_name)) >= MAX_LOANS_PER_MEMBER:  # R3
        raise ApiError(409, "LOAN_LIMIT", f"동시에 최대 {MAX_LOANS_PER_MEMBER}권까지 대출할 수 있습니다")
    loan = {
        "id": next(store._loan_ids),
        "book_id": body.book_id,
        "member_name": body.member_name,
        "loaned_at": datetime.now(timezone.utc),
        "returned_at": None,
    }
    store.loans[loan["id"]] = loan
    return loan


@app.post("/loans/{loan_id}/return", response_model=Loan)
def return_loan(loan_id: int):
    loan = store.loans.get(loan_id)
    if loan is None:  # R1
        raise ApiError(404, "LOAN_NOT_FOUND", f"대출 기록을 찾을 수 없습니다: {loan_id}")
    if loan["returned_at"] is not None:  # R4
        raise ApiError(409, "ALREADY_RETURNED", f"이미 반납된 대출입니다: {loan_id}")
    loan["returned_at"] = datetime.now(timezone.utc)
    return loan


@app.get("/members/{member_name}/loans", response_model=list[Loan])
def member_loans(member_name: str):
    return store.active_loans_of(member_name)
