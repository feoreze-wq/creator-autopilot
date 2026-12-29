"""쿠팡 파트너스 상품 마케팅용 product_pack.json 스키마 (수동 입력·Open API 공용)."""

from __future__ import annotations

from enum import Enum
from pathlib import Path
from urllib.parse import urlparse

from pydantic import BaseModel, Field, field_validator

COUPANG_OFFICIAL_HOSTS: frozenset[str] = frozenset({"link.coupang.com", "coupa.ng"})
PRODUCT_PACK_REL_PATH = Path("01_collect") / "product_pack.json"


def is_official_affiliate_link(url: str) -> bool:
    """쿠팡 파트너스 공식 간편링크(link.coupang.com / coupa.ng)만 허용한다."""
    parsed = urlparse(url.strip())
    return parsed.scheme == "https" and (parsed.hostname or "") in COUPANG_OFFICIAL_HOSTS


class ProductSource(str, Enum):
    manual = "manual"
    api = "api"


class ProductItem(BaseModel):
    """단일 추천 상품."""

    name: str = Field(..., min_length=1)
    affiliate_url: str
    category: str = ""
    image_path: str = ""
    is_rocket: bool = False
    price_note: str = ""
    target_user: str = ""
    pros: str = ""
    cons: str = ""
    tested: bool = False
    source: ProductSource = ProductSource.manual
    fetched_at: str = ""

    @field_validator("affiliate_url")
    @classmethod
    def validate_affiliate_url(cls, value: str) -> str:
        if not is_official_affiliate_link(value):
            raise ValueError(
                f"쿠팡 파트너스 공식 간편링크(https://link.coupang.com/… 또는 https://coupa.ng/…)만 허용됩니다: {value!r}"
            )
        return value.strip()


class ProductPack(BaseModel):
    """runs/{run_id}/01_collect/product_pack.json."""

    run_id: str = Field(..., min_length=1)
    items: list[ProductItem] = Field(..., min_length=1)
    sub_id: str = ""


def save_product_pack(run_dir: Path, pack: ProductPack) -> Path:
    path = run_dir / PRODUCT_PACK_REL_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(pack.model_dump_json(indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)
    return path


def load_product_pack(run_dir: Path) -> ProductPack:
    path = run_dir / PRODUCT_PACK_REL_PATH
    if not path.is_file():
        raise FileNotFoundError(f"product_pack.json 파일이 없습니다: {path}")
    return ProductPack.model_validate_json(path.read_text(encoding="utf-8"))
