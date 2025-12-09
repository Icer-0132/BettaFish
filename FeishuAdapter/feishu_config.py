# -*- coding: utf-8 -*-
"""
飞书适配器配置文件

此模块使用 pydantic-settings 管理飞书API相关配置，支持从环境变量和 .env 文件自动加载。
与主项目配置保持一致的风格。
"""

from pathlib import Path
from pydantic_settings import BaseSettings
from pydantic import Field, ConfigDict
from typing import Optional, Dict, List
from loguru import logger


# 计算 .env 优先级：优先当前工作目录，其次项目根目录
PROJECT_ROOT: Path = Path(__file__).resolve().parent.parent
CWD_ENV: Path = Path.cwd() / ".env"
ENV_FILE: str = str(CWD_ENV if CWD_ENV.exists() else (PROJECT_ROOT / ".env"))


class FeishuSettings(BaseSettings):
    """
    飞书API配置；支持 .env 和环境变量自动加载。
    """
    # ================== 飞书应用凭证 ====================
    FEISHU_APP_ID: str = Field("", description="飞书应用的 App ID")
    FEISHU_APP_SECRET: str = Field("", description="飞书应用的 App Secret")

    # ================== 飞书API基础配置 ====================
    FEISHU_BASE_URL: str = Field(
        "https://open.feishu.cn/open-apis",
        description="飞书开放平台API基础URL"
    )
    FEISHU_TOKEN_EXPIRE_BUFFER: int = Field(
        300,
        description="Token过期缓冲时间（秒），提前刷新Token"
    )

    # ================== 多维表格配置 ====================
    # 每个平台对应一个多维表格（Bitable）
    FEISHU_BITABLE_APP_TOKEN: str = Field(
        "",
        description="飞书多维表格的 App Token（整个多维表格的唯一标识）"
    )

    # 数据表ID映射（与原MySQL表名对应）
    FEISHU_TABLE_BILIBILI_VIDEO: str = Field("", description="B站视频表的Table ID")
    FEISHU_TABLE_BILIBILI_VIDEO_COMMENT: str = Field("", description="B站视频评论表的Table ID")
    FEISHU_TABLE_DOUYIN_AWEME: str = Field("", description="抖音视频表的Table ID")
    FEISHU_TABLE_DOUYIN_AWEME_COMMENT: str = Field("", description="抖音评论表的Table ID")
    FEISHU_TABLE_KUAISHOU_VIDEO: str = Field("", description="快手视频表的Table ID")
    FEISHU_TABLE_KUAISHOU_VIDEO_COMMENT: str = Field("", description="快手评论表的Table ID")
    FEISHU_TABLE_WEIBO_NOTE: str = Field("", description="微博内容表的Table ID")
    FEISHU_TABLE_WEIBO_NOTE_COMMENT: str = Field("", description="微博评论表的Table ID")
    FEISHU_TABLE_XHS_NOTE: str = Field("", description="小红书笔记表的Table ID")
    FEISHU_TABLE_XHS_NOTE_COMMENT: str = Field("", description="小红书评论表的Table ID")
    FEISHU_TABLE_ZHIHU_CONTENT: str = Field("", description="知乎内容表的Table ID")
    FEISHU_TABLE_ZHIHU_COMMENT: str = Field("", description="知乎评论表的Table ID")
    FEISHU_TABLE_TIEBA_NOTE: str = Field("", description="贴吧帖子表的Table ID")
    FEISHU_TABLE_TIEBA_COMMENT: str = Field("", description="贴吧评论表的Table ID")
    FEISHU_TABLE_DAILY_NEWS: str = Field("", description="每日新闻表的Table ID")

    # ================== 请求配置 ====================
    FEISHU_REQUEST_TIMEOUT: int = Field(30, description="API请求超时时间（秒）")
    FEISHU_MAX_RETRIES: int = Field(3, description="API请求最大重试次数")
    FEISHU_PAGE_SIZE: int = Field(100, description="分页查询每页记录数（最大500）")

    # ================== 搜索配置（与原InsightEngine保持一致） ====================
    DEFAULT_SEARCH_HOT_CONTENT_LIMIT: int = Field(100, description="热榜内容默认最大数")
    DEFAULT_SEARCH_TOPIC_GLOBALLY_LIMIT_PER_TABLE: int = Field(50, description="按表全局话题最大数")
    DEFAULT_SEARCH_TOPIC_BY_DATE_LIMIT_PER_TABLE: int = Field(100, description="按日期话题最大数")
    DEFAULT_GET_COMMENTS_FOR_TOPIC_LIMIT: int = Field(500, description="单话题评论最大数")
    DEFAULT_SEARCH_TOPIC_ON_PLATFORM_LIMIT: int = Field(200, description="平台搜索话题最大数")

    model_config = ConfigDict(
        env_file=ENV_FILE,
        env_prefix="",
        case_sensitive=False,
        extra="allow"
    )

    def get_table_id_mapping(self) -> Dict[str, str]:
        """
        获取MySQL表名到飞书Table ID的映射

        Returns:
            Dict[str, str]: 表名 -> Table ID 的映射字典
        """
        return {
            "bilibili_video": self.FEISHU_TABLE_BILIBILI_VIDEO,
            "bilibili_video_comment": self.FEISHU_TABLE_BILIBILI_VIDEO_COMMENT,
            "douyin_aweme": self.FEISHU_TABLE_DOUYIN_AWEME,
            "douyin_aweme_comment": self.FEISHU_TABLE_DOUYIN_AWEME_COMMENT,
            "kuaishou_video": self.FEISHU_TABLE_KUAISHOU_VIDEO,
            "kuaishou_video_comment": self.FEISHU_TABLE_KUAISHOU_VIDEO_COMMENT,
            "weibo_note": self.FEISHU_TABLE_WEIBO_NOTE,
            "weibo_note_comment": self.FEISHU_TABLE_WEIBO_NOTE_COMMENT,
            "xhs_note": self.FEISHU_TABLE_XHS_NOTE,
            "xhs_note_comment": self.FEISHU_TABLE_XHS_NOTE_COMMENT,
            "zhihu_content": self.FEISHU_TABLE_ZHIHU_CONTENT,
            "zhihu_comment": self.FEISHU_TABLE_ZHIHU_COMMENT,
            "tieba_note": self.FEISHU_TABLE_TIEBA_NOTE,
            "tieba_comment": self.FEISHU_TABLE_TIEBA_COMMENT,
            "daily_news": self.FEISHU_TABLE_DAILY_NEWS,
        }

    def get_content_tables(self) -> List[str]:
        """获取所有内容表名（非评论表）"""
        return [
            "bilibili_video", "douyin_aweme", "kuaishou_video",
            "weibo_note", "xhs_note", "zhihu_content", "tieba_note", "daily_news"
        ]

    def get_comment_tables(self) -> List[str]:
        """获取所有评论表名"""
        return [
            "bilibili_video_comment", "douyin_aweme_comment", "kuaishou_video_comment",
            "weibo_note_comment", "xhs_note_comment", "zhihu_comment", "tieba_comment"
        ]


# 创建全局配置实例
feishu_settings = FeishuSettings()


def reload_feishu_settings() -> FeishuSettings:
    """
    重新加载飞书配置

    Returns:
        FeishuSettings: 新创建的配置实例
    """
    global feishu_settings
    feishu_settings = FeishuSettings()
    return feishu_settings
