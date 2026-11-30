from tests.conftest import assert_error


# ---------- 기본 동작 ----------
def test_create_and_list_books(client, make_book):
    b1, b2 = make_book("책1", "저자1"), make_book("책2", "저자2")
    client.post("/loans", json={"book_id": b1["id"], "member_name": "kim"})

    all_books = client.get("/books").json()
    assert len(all_books) == 2

    available = client.get("/books?available=true").json()
    assert [b["id"] for b in available] == [b2["id"]]

    on_loan = client.get("/books?available=false").json()
    assert [b["id"] for b in on_loan] == [b1["id"]]


def test_loan_return_and_member_loans(client, make_book):
    book = make_book()
    res = client.post("/loans", json={"book_id": book["id"], "member_name": "kim"})
    assert res.status_code == 201
    loan = res.json()

    assert [l["id"] for l in client.get("/members/kim/loans").json()] == [loan["id"]]

    res = client.post(f"/loans/{loan['id']}/return")
    assert res.status_code == 200
    assert res.json()["returned_at"] is not None
    assert client.get("/members/kim/loans").json() == []
    assert client.get("/books?available=true").json()[0]["id"] == book["id"]


# ---------- R1: 없는 책·대출 → 404 ----------
def test_r1_loan_unknown_book(client):
    res = client.post("/loans", json={"book_id": 999, "member_name": "kim"})
    assert_error(res, 404, "BOOK_NOT_FOUND")


def test_r1_return_unknown_loan(client):
    res = client.post("/loans/999/return")
    assert_error(res, 404, "LOAN_NOT_FOUND")


# ---------- R2: 이미 대출 중인 책 → 409 ----------
def test_r2_book_already_on_loan(client, make_book):
    book = make_book()
    client.post("/loans", json={"book_id": book["id"], "member_name": "kim"})
    res = client.post("/loans", json={"book_id": book["id"], "member_name": "lee"})
    assert_error(res, 409, "BOOK_ON_LOAN")


def test_r2_book_loanable_again_after_return(client, make_book):
    book = make_book()
    loan = client.post("/loans", json={"book_id": book["id"], "member_name": "kim"}).json()
    client.post(f"/loans/{loan['id']}/return")
    res = client.post("/loans", json={"book_id": book["id"], "member_name": "lee"})
    assert res.status_code == 201


# ---------- R3: 한 회원 동시 최대 3권 → 409 ----------
def test_r3_loan_limit(client, make_book):
    books = [make_book(f"책{i}") for i in range(4)]
    for b in books[:3]:
        assert client.post("/loans", json={"book_id": b["id"], "member_name": "kim"}).status_code == 201
    res = client.post("/loans", json={"book_id": books[3]["id"], "member_name": "kim"})
    assert_error(res, 409, "LOAN_LIMIT")
    # 다른 회원은 영향 없음
    assert client.post("/loans", json={"book_id": books[3]["id"], "member_name": "lee"}).status_code == 201


def test_r3_limit_frees_after_return(client, make_book):
    books = [make_book(f"책{i}") for i in range(4)]
    loans = [client.post("/loans", json={"book_id": b["id"], "member_name": "kim"}).json() for b in books[:3]]
    client.post(f"/loans/{loans[0]['id']}/return")
    res = client.post("/loans", json={"book_id": books[3]["id"], "member_name": "kim"})
    assert res.status_code == 201


# ---------- R4: 이미 반납한 대출 재반납 → 409 ----------
def test_r4_already_returned(client, make_book):
    book = make_book()
    loan = client.post("/loans", json={"book_id": book["id"], "member_name": "kim"}).json()
    assert client.post(f"/loans/{loan['id']}/return").status_code == 200
    res = client.post(f"/loans/{loan['id']}/return")
    assert_error(res, 409, "ALREADY_RETURNED")


# ---------- 공통 에러 형식 ----------
def test_validation_error_format(client):
    res = client.post("/books", json={"title": "제목만"})
    assert_error(res, 422, "VALIDATION_ERROR")
