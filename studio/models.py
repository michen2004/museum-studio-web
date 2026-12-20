from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Profile(Model):
    nickname: str = Field("", max_length=30)
    age: int | None = Field(None, ge=1, le=120)
    occupation: str = Field("", max_length=90)
    interests: str = Field("", max_length=210)
    level: Literal["自动", "入门", "进阶", "专业"] = "自动"


class Source(Model):
    url: str = Field(max_length=600)
    quote: str = Field(min_length=8, max_length=500)
    claim: str = Field(min_length=3, max_length=150)
    kind: Literal["本体", "情境", "对照"] = "本体"


class PreferenceVote(Model):
    topic_id: str = Field(pattern=r"^[a-f0-9]{16}$")
    vote: Literal["more", "less"]
    angles: list[Literal["历史沿革","艺术表现","工艺技术","民俗文化","当代价值"]] = Field(min_length=1,max_length=5)


class Brief(Model):
    case: Literal["auto", "ford", "jar", "bridge", "letters", "custom"] = "auto"
    cinema: bool = False
    artifact: str = Field("", max_length=300)
    question: str = Field("", max_length=340)
    profile: Profile = Field(default_factory=Profile)
    style: Literal["自动", "电影叙事", "结构图解", "艺术赏析", "绘本故事", "档案纪实"] = "自动"
    angle: Literal["自动", "历史沿革", "艺术表现", "工艺技术", "民俗文化", "当代价值"] = "自动"
    duration: int = Field(150, ge=120, le=300)
    provider: Literal["auto", "deepseek", "local", "library"] = "deepseek"
    sources: list[Source] = Field(default_factory=list, max_length=8)
    pages: list[str] = Field(default_factory=list, max_length=3)
    auto_research: bool = True
    strict_gallery: bool = False
    recognize: bool = False
    suggest: bool = True
    # 老任务可用旧规则复跑，新控制台显式传入个性化与分镜开关。
    personalize: bool = False
    history_context: bool = False
    votes: list[PreferenceVote] = Field(default_factory=list,max_length=40)
    draft_only: bool = False
    topic_id: str = Field("", pattern=r"^(?:[a-f0-9]{16})?$")
    pitch: str = Field("", max_length=340)
    cloud_identify: bool = False
    reuse: bool = True

    @model_validator(mode="after")
    def valid(self):
        if self.topic_id and (not self.personalize or not self.suggest or self.question):
            raise ValueError("选定推荐题需要开启推荐，且不能覆盖已填写的问题")
        if self.cloud_identify and (not self.recognize or self.provider not in ("auto", "deepseek")):
            raise ValueError("云端辅助识图须单独勾选图片比对并选择云端模型")
        if self.cinema:
            if self.provider == "library":
                raise ValueError("全新微电影需使用本地 Qwen 或 DeepSeek 编剧")
            self.reuse = False
            self.style = "电影叙事"
        if self.case == "custom" and not (self.artifact or self.recognize):
            raise ValueError("请填写文物名称，或开启本地图片比对")
        return self


class ShotText(Model):
    label: str = Field(min_length=2, max_length=14)
    kind: Literal["史实", "观察", "原理", "演绎", "待考", "对照"]
    evidence: list[str]
    speaker: str = Field(min_length=1, max_length=10)
    tone: Literal["平静", "好奇", "轻快", "紧张", "低声", "感慨", "坚定"]
    line: str = Field(min_length=2, max_length=56)
    frame: str = Field(min_length=3, max_length=260)
    action: str = Field(min_length=2, max_length=180)
    camera: str = Field(min_length=2, max_length=80)
    sound: str = Field(min_length=2, max_length=60)
    visual: Literal["photo", "h3", "archive", "bridge", "jar", "diagram"]
    motif: str = Field(max_length=18)
