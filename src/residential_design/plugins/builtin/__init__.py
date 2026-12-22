from __future__ import annotations

from .asset_provider import AssetProviderPlugin
from .brand_sourcing import BrandSourcingPlugin
from .capture_to_asset import CaptureToAssetPlugin
from .plan_from_description import PlanFromDescriptionPlugin
from .plan_from_image import PlanFromImagePlugin
from .product_to_model import ProductToModelPlugin

BUILTIN_PLUGINS = [
    CaptureToAssetPlugin(),
    PlanFromDescriptionPlugin(),
    PlanFromImagePlugin(),
    ProductToModelPlugin(),
    AssetProviderPlugin(),
    BrandSourcingPlugin(),
]

__all__ = [
    "BUILTIN_PLUGINS",
    "AssetProviderPlugin",
    "BrandSourcingPlugin",
    "CaptureToAssetPlugin",
    "PlanFromDescriptionPlugin",
    "PlanFromImagePlugin",
    "ProductToModelPlugin",
]
