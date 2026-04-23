from pydantic import BaseModel, field_validator


class WebhookPayload(BaseModel):
    resource_url: str
    resource_type: str = "ORDER_NOTIFY"

    @field_validator("resource_url")
    @classmethod
    def must_contain_order_id(cls, v: str) -> str:
        parts = v.rstrip("/").split("/")
        if not parts[-1].isdigit():
            raise ValueError(
                f"resource_url must end with a numeric order ID, got: '{v}'"
            )
        return v

    @property
    def order_id(self) -> str:
        return self.resource_url.rstrip("/").split("/")[-1]
