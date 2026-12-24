"""What the classifier takes in and gives back. The model is asked to fill in the schema made from `Answer`."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Shape(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, str_min_length=1)


class Task(Shape):
    task: str
    risk_zone: Literal["none", "security", "irreversible-data", "guards", "hooks", "installs", "auth"]
    acceptance: str


class Answer(Shape):
    why: str = Field(description="One sentence: the fact that decided the model, and the one that decided the effort.")
    model: Literal["haiku", "sonnet", "opus", "fable"]
    effort: Literal["low", "medium", "high", "xhigh"]
