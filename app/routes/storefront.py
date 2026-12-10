from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse

from app.database import (
    add_review,
    get_author_by_slug,
    get_book_by_slug,
    get_filter_options,
    get_home_data,
    get_publisher_by_slug,
    query_books,
    search_quick,
)
from app.templating import render

router = APIRouter()


@router.get("/")
def home(request: Request):
    data = get_home_data()
    return render(request, "home.html", {"data": data})


@router.get("/books")
def catalog_page(
    request: Request,
    q: str = "",
    category: str = "",
    author: str = "",
    publisher: str = "",
    language: str = "",
    binding: str = "",
    price_range: str = "",
    in_stock: str = "",
    shelf: str = "",
    sort: str = "featured",
):
    in_stock_bool = in_stock in ("1", "true", "on", "yes")
    books = query_books(
        q=q,
        category=category,
        author=author,
        publisher=publisher,
        language=language,
        binding=binding,
        price_range=price_range,
        in_stock=in_stock_bool,
        shelf=shelf,
        sort=sort,
    )
    filters = get_filter_options()
    active_filters = {
        "q": q,
        "category": category,
        "author": author,
        "publisher": publisher,
        "language": language,
        "binding": binding,
        "price_range": price_range,
        "in_stock": in_stock_bool,
        "shelf": shelf,
        "sort": sort,
    }
    return render(
        request,
        "catalog.html",
        {"books": books, "filters": filters, "active_filters": active_filters},
    )


@router.get("/books/partial")
def catalog_partial(
    request: Request,
    q: str = "",
    category: str = "",
    author: str = "",
    publisher: str = "",
    language: str = "",
    binding: str = "",
    price_range: str = "",
    in_stock: str = "",
    shelf: str = "",
    sort: str = "featured",
):
    in_stock_bool = in_stock in ("1", "true", "on", "yes")
    books = query_books(
        q=q,
        category=category,
        author=author,
        publisher=publisher,
        language=language,
        binding=binding,
        price_range=price_range,
        in_stock=in_stock_bool,
        shelf=shelf,
        sort=sort,
    )
    active_filters = {
        "q": q,
        "category": category,
        "author": author,
        "publisher": publisher,
        "language": language,
        "binding": binding,
        "price_range": price_range,
        "in_stock": in_stock_bool,
        "shelf": shelf,
        "sort": sort,
    }
    return render(
        request,
        "partials/catalog_results.html",
        {"books": books, "active_filters": active_filters},
    )


@router.get("/api/search")
def quick_search(request: Request, q: str = ""):
    results = search_quick(q)
    return render(request, "partials/search_dropdown.html", {"results": results, "q": q.strip()})


@router.get("/api/books/{slug}/sample")
def book_sample_api(slug: str):
    book = get_book_by_slug(slug)
    if not book:
        raise HTTPException(status_code=404, detail="Book not found")
    return JSONResponse(
        {
            "id": book["id"],
            "slug": book["slug"],
            "title_en": book["title_en"],
            "title_bn": book["title_bn"],
            "author_en": book["author_name_en"],
            "author_bn": book["author_name_bn"],
            "price": book["price"],
            "original_price": book["original_price"],
            "cover_url": book["cover_url"],
            "bg_from": book["palette"]["bg_from"],
            "bg_to": book["palette"]["bg_to"],
            "accent": book["palette"]["accent"],
            "text": book["palette"]["text"],
            "sample_pages": book["sample_pages"],
        }
    )


@router.get("/books/{slug}")
def book_detail(request: Request, slug: str):
    book = get_book_by_slug(slug)
    if not book:
        raise HTTPException(status_code=404, detail="Book not found")
    return render(request, "book_detail.html", {"book": book})


@router.post("/books/{slug}/reviews")
def submit_review(
    slug: str,
    reader_name: str = Form(...),
    rating: int = Form(5),
    comment: str = Form(...),
):
    book = get_book_by_slug(slug)
    if not book:
        raise HTTPException(status_code=404, detail="Book not found")
    if reader_name.strip() and comment.strip():
        add_review(book["id"], reader_name, rating, comment)
    return RedirectResponse(url=f"/books/{slug}", status_code=303)


@router.get("/authors")
def authors_directory(request: Request):
    filters = get_filter_options()
    return render(request, "authors.html", {"authors": filters["authors"]})


@router.get("/authors/{slug}")
def author_detail(request: Request, slug: str):
    author = get_author_by_slug(slug)
    if not author:
        raise HTTPException(status_code=404, detail="Author not found")
    return render(request, "author_detail.html", {"author": author})


@router.get("/publishers")
def publishers_directory(request: Request):
    filters = get_filter_options()
    return render(request, "publishers.html", {"publishers": filters["publishers"]})


@router.get("/publishers/{slug}")
def publisher_detail(request: Request, slug: str):
    publisher = get_publisher_by_slug(slug)
    if not publisher:
        raise HTTPException(status_code=404, detail="Publisher not found")
    return render(request, "publisher_detail.html", {"publisher": publisher})
