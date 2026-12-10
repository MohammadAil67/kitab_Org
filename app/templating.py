import json
from typing import Any, Dict

from fastapi import Request
from fastapi.templating import Jinja2Templates

from app.config import TEMPLATES_DIR
from app.database import get_filter_options

BN_DIGITS = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")

templates = Jinja2Templates(directory=str(TEMPLATES_DIR))


def to_bn_digits(value: Any) -> str:
    return str(value).translate(BN_DIGITS)


def attr_tojson(value: Any) -> str:
    # Return a plain str (not Markup) so Jinja2 autoescaping encodes quotes as &quot;
    # for safe interpolation inside double-quoted Alpine.js HTML attributes.
    return json.dumps(value, ensure_ascii=False)


templates.env.filters["bn_digits"] = to_bn_digits
templates.env.filters["tojson"] = attr_tojson


def render(request: Request, template_name: str, context: Dict[str, Any], status_code: int = 200):
    filters = get_filter_options()
    lang = request.cookies.get("ak_lang", "en")
    merged = {
        "request": request,
        "lang": lang if lang in ("en", "bn") else "en",
        "nav_categories": filters["categories"],
        **context,
    }
    return templates.TemplateResponse(request, template_name, merged, status_code=status_code)
