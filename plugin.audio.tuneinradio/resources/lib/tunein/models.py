from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from typing import List, Optional, Set, Tuple


class Model:
    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict):
        return cls(**data)


@dataclass
class Item(Model):
    guide_id: str
    title: str
    kind: str  # "station", "show", "episode", "category" or "text"
    subtitle: str = ""
    image: str = ""
    playable: bool = False
    browse_url: str = ""
    premium: bool = False
    is_favorite: bool = False
    bitrate: int = 0
    start: str = ""
    duration: int = 0
    unavailable: bool = False  # TuneIn refuses to play it, without saying why

    def times(self) -> Optional[Tuple[datetime, datetime]]:
        """When a scheduled show starts and ends, in local time. TuneIn's times are GMT."""
        try:
            start = datetime.fromisoformat(self.start).replace(tzinfo=timezone.utc).astimezone()
            return start, start + timedelta(seconds=self.duration)
        except (ValueError, OverflowError):
            return None


@dataclass
class Shelf(Model):
    title: str
    items: List[Item]
    more_url: str = ""

    @classmethod
    def from_dict(cls, data: dict):
        return cls(**dict(data, items=[Item.from_dict(i) for i in data["items"]]))


def guide_ids(shelves: List[Shelf]) -> Set[str]:
    return {item.guide_id for shelf in shelves for item in shelf.items if item.guide_id}


@dataclass
class Profile(Model):
    item: Item
    description: str = ""
    location: str = ""
    genre: str = ""
    slogan: str = ""
    has_schedule: bool = False
    shelves: List[Shelf] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict):
        return cls(**dict(data, item=Item.from_dict(data["item"]),
                          shelves=[Shelf.from_dict(s) for s in data.get("shelves", [])]))


@dataclass
class Stream(Model):
    url: str
    bitrate: int = 0
    media_type: str = ""
    reliability: int = 0
    is_direct: bool = True
    is_hls: bool = False
    playable: bool = True


@dataclass
class NowPlaying(Model):
    title: str
    subtitle: str = ""
    image: str = ""


@dataclass
class Account(Model):
    username: str
    display_name: str = ""
