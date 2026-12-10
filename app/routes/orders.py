from typing import List

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.database import calculate_discount, create_order, get_order_by_number, track_order
from app.templating import render

router = APIRouter()


class CartLineIn(BaseModel):
    id: int
    qty: int = Field(default=1, ge=1, le=25)


class OrderCreateIn(BaseModel):
    customer_name: str = Field(..., min_length=2, max_length=120)
    phone: str = Field(..., min_length=6, max_length=30)
    email: str = ""
    city: str = Field(..., min_length=2, max_length=80)
    address: str = Field(..., min_length=4, max_length=300)
    delivery_zone: str = "dhaka"
    payment_method: str = "Cash on Delivery"
    payment_ref: str = ""
    promo_code: str = ""
    notes: str = ""
    items: List[CartLineIn]


@router.get("/checkout")
def checkout_page(request: Request):
    return render(request, "checkout.html", {})


@router.get("/api/promo/validate")
def validate_promo(code: str = "", subtotal: int = 0):
    discount, valid_code = calculate_discount(max(0, subtotal), code)
    if not valid_code:
        return JSONResponse({"valid": False, "discount": 0, "code": ""})
    return JSONResponse({"valid": True, "discount": discount, "code": valid_code})


@router.post("/api/orders")
def place_order_api(payload: OrderCreateIn):
    try:
        order = create_order(
            customer_name=payload.customer_name,
            phone=payload.phone,
            email=payload.email,
            city=payload.city,
            address=payload.address,
            delivery_zone=payload.delivery_zone,
            payment_method=payload.payment_method,
            payment_ref=payload.payment_ref,
            promo_code=payload.promo_code,
            notes=payload.notes,
            cart_items=[item.model_dump() for item in payload.items],
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return JSONResponse({"order_number": order["order_number"], "total": order["total"]})


@router.get("/order/{order_number}")
def order_confirmation(request: Request, order_number: str):
    order = get_order_by_number(order_number)
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    return render(request, "order_success.html", {"order": order})


@router.get("/track-order")
def track_order_page(request: Request, order_number: str = "", phone: str = ""):
    order = None
    searched = False
    if order_number.strip() and phone.strip():
        searched = True
        order = track_order(order_number, phone)
    return render(
        request,
        "track_order.html",
        {
            "order": order,
            "searched": searched,
            "order_number": order_number,
            "phone": phone,
        },
    )
