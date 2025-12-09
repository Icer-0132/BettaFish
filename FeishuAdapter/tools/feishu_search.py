# -*- coding: utf-8 -*-
"""
专为 AI Agent 设计的飞书多维表格舆情数据查询工具集 (FeishuMediaDB)

版本: 1.0
基于: InsightEngine/tools/search.py (MediaCrawlerDB v3.0)

此模块是原 MediaCrawlerDB 的飞书适配版本，保持完全相同的接口和功能，
但底层使用飞书多维表格API替代MySQL数据库查询。

主要工具:
- search_hot_content: 查找指定时间范围内的综合热度最高的内容。
- search_topic_globally: 在整个数据库中全局搜索与特定话题相关的所有内容和评论。
- search_topic_by_date: 在指定的历史日期范围内搜索与特定话题相关的内容。
- get_comments_for_topic: 专门提取公众对于某一特定话题的评论数据。
- search_topic_on_platform: 在指定的单个社交媒体平台上搜索特定话题。
"""

import asyncio
from typing import List, Dict, Any, Optional, Literal
from dataclasses import dataclass, field
from datetime import datetime, timedelta, date
from loguru import logger

from ..feishu_config import feishu_settings
from ..utils.feishu_db import FeishuDBAdapter, FieldMapper, FilterConverter


# --- 1. 数据结构定义（与原MediaCrawlerDB完全一致） ---

@dataclass
class QueryResult:
    """统一的数据库查询结果数据类"""
    platform: str
    content_type: str
    title_or_content: str
    author_nickname: Optional[str] = None
    url: Optional[str] = None
    publish_time: Optional[datetime] = None
    engagement: Dict[str, int] = field(default_factory=dict)
    source_keyword: Optional[str] = None
    hotness_score: float = 0.0
    source_table: str = ""


@dataclass
class DBResponse:
    """封装工具的完整返回结果"""
    tool_name: str
    parameters: Dict[str, Any]
    results: List[QueryResult] = field(default_factory=list)
    results_count: int = 0
    error_message: Optional[str] = None


# --- 2. 核心客户端：飞书版舆情数据库查询工具集 ---

class FeishuMediaDB:
    """
    飞书版舆情数据库查询工具集

    与原 MediaCrawlerDB 保持完全相同的接口，底层使用飞书多维表格API。
    """

    # 热度权重定义（与原版一致）
    W_LIKE = 1.0
    W_COMMENT = 5.0
    W_SHARE = 10.0
    W_VIEW = 0.1
    W_DANMAKU = 0.5

    # 表配置：定义每个平台表的字段映射
    TABLE_CONFIGS = {
        "bilibili_video": {
            "type": "video",
            "platform": "bilibili",
            "title_field": "title",
            "content_fields": ["title", "desc", "source_keyword"],
            "author_field": "nickname",
            "url_field": "video_url",
            "time_field": "create_time",
            "time_type": "sec",  # 秒级时间戳
            "engagement_fields": {
                "likes": "liked_count",
                "comments": "video_comment",
                "shares": "video_share_count",
                "favorites": "video_favorite_count",
                "coins": "video_coin_count",
                "danmaku": "video_danmaku",
                "views": "video_play_count",
            },
        },
        "bilibili_video_comment": {
            "type": "comment",
            "platform": "bilibili",
            "content_fields": ["content"],
            "author_field": "nickname",
            "time_field": "create_time",
            "engagement_fields": {"likes": "comment_like_count"},
        },
        "douyin_aweme": {
            "type": "video",
            "platform": "douyin",
            "title_field": "title",
            "content_fields": ["title", "desc", "source_keyword"],
            "author_field": "nickname",
            "url_field": "aweme_url",
            "time_field": "create_time",
            "time_type": "ms",  # 毫秒级时间戳
            "engagement_fields": {
                "likes": "liked_count",
                "comments": "comment_count",
                "shares": "share_count",
                "favorites": "collected_count",
            },
        },
        "douyin_aweme_comment": {
            "type": "comment",
            "platform": "douyin",
            "content_fields": ["content"],
            "author_field": "nickname",
            "time_field": "create_time",
            "engagement_fields": {"likes": "comment_like_count"},
        },
        "kuaishou_video": {
            "type": "video",
            "platform": "kuaishou",
            "title_field": "title",
            "content_fields": ["title", "desc", "source_keyword"],
            "author_field": "nickname",
            "url_field": "video_url",
            "time_field": "create_time",
            "time_type": "ms",
            "engagement_fields": {
                "likes": "liked_count",
                "views": "viewd_count",
            },
        },
        "kuaishou_video_comment": {
            "type": "comment",
            "platform": "kuaishou",
            "content_fields": ["content"],
            "author_field": "nickname",
            "time_field": "create_time",
            "engagement_fields": {"likes": "comment_like_count"},
        },
        "weibo_note": {
            "type": "note",
            "platform": "weibo",
            "title_field": "content",
            "content_fields": ["content", "source_keyword"],
            "author_field": "nickname",
            "url_field": "note_url",
            "time_field": "create_date_time",
            "time_type": "str",  # 字符串格式时间
            "engagement_fields": {
                "likes": "liked_count",
                "comments": "comments_count",
                "shares": "shared_count",
            },
        },
        "weibo_note_comment": {
            "type": "comment",
            "platform": "weibo",
            "content_fields": ["content"],
            "author_field": "nickname",
            "time_field": "create_date_time",
            "engagement_fields": {"likes": "comment_like_count"},
        },
        "xhs_note": {
            "type": "note",
            "platform": "xhs",
            "title_field": "title",
            "content_fields": ["title", "desc", "tag_list", "source_keyword"],
            "author_field": "nickname",
            "url_field": "note_url",
            "time_field": "time",
            "time_type": "ms",
            "engagement_fields": {
                "likes": "liked_count",
                "comments": "comment_count",
                "shares": "share_count",
                "favorites": "collected_count",
            },
        },
        "xhs_note_comment": {
            "type": "comment",
            "platform": "xhs",
            "content_fields": ["content"],
            "author_field": "nickname",
            "time_field": "time",
            "engagement_fields": {"likes": "comment_like_count"},
        },
        "zhihu_content": {
            "type": "content",
            "platform": "zhihu",
            "title_field": "title",
            "content_fields": ["title", "desc", "content_text", "source_keyword"],
            "author_field": "user_nickname",
            "url_field": "content_url",
            "time_field": "created_time",
            "time_type": "sec_str",  # 字符串格式的秒级时间戳
            "engagement_fields": {
                "likes": "voteup_count",
                "comments": "comment_count",
            },
        },
        "zhihu_comment": {
            "type": "comment",
            "platform": "zhihu",
            "content_fields": ["content"],
            "author_field": "user_nickname",
            "time_field": "created_time",
            "engagement_fields": {"likes": "comment_like_count"},
        },
        "tieba_note": {
            "type": "note",
            "platform": "tieba",
            "title_field": "title",
            "content_fields": ["title", "desc", "source_keyword"],
            "author_field": "user_name",
            "url_field": "url",
            "time_field": "publish_time",
            "time_type": "str",
            "engagement_fields": {
                "comments": "total_replay_num",
            },
        },
        "tieba_comment": {
            "type": "comment",
            "platform": "tieba",
            "content_fields": ["content"],
            "author_field": "user_name",
            "time_field": "publish_time",
            "engagement_fields": {"likes": "like_count"},
        },
        "daily_news": {
            "type": "news",
            "platform": "daily",
            "title_field": "title",
            "content_fields": ["title"],
            "time_field": "crawl_date",
            "time_type": "date_str",
            "engagement_fields": {},
        },
    }

    # 平台到表名的映射
    PLATFORM_TABLES = {
        "bilibili": ["bilibili_video", "bilibili_video_comment"],
        "douyin": ["douyin_aweme", "douyin_aweme_comment"],
        "kuaishou": ["kuaishou_video", "kuaishou_video_comment"],
        "weibo": ["weibo_note", "weibo_note_comment"],
        "xhs": ["xhs_note", "xhs_note_comment"],
        "zhihu": ["zhihu_content", "zhihu_comment"],
        "tieba": ["tieba_note", "tieba_comment"],
    }

    def __init__(self):
        """初始化客户端"""
        self.adapter = FeishuDBAdapter()
        self._field_mapper = FieldMapper()

    @staticmethod
    def _to_datetime(ts: Any) -> Optional[datetime]:
        """将各种时间格式转换为datetime对象"""
        if not ts:
            return None
        try:
            if isinstance(ts, datetime):
                return ts
            if isinstance(ts, date):
                return datetime.combine(ts, datetime.min.time())
            if isinstance(ts, (int, float)) or str(ts).isdigit():
                val = float(ts)
                return datetime.fromtimestamp(val / 1000 if val > 1_000_000_000_000 else val)
            if isinstance(ts, str):
                return datetime.fromisoformat(ts.split("+")[0].strip())
        except (ValueError, TypeError):
            return None

    def _extract_engagement(self, row: Dict[str, Any], config: Dict[str, Any]) -> Dict[str, int]:
        """从数据行中提取并统一互动指标"""
        engagement = {}
        engagement_fields = config.get("engagement_fields", {})

        for key, col in engagement_fields.items():
            if col in row and row[col] is not None:
                try:
                    engagement[key] = int(row[col])
                except (ValueError, TypeError):
                    engagement[key] = 0
        return engagement

    def _calculate_hotness(self, engagement: Dict[str, int]) -> float:
        """计算综合热度分值"""
        return (
            engagement.get("likes", 0) * self.W_LIKE +
            engagement.get("comments", 0) * self.W_COMMENT +
            engagement.get("shares", 0) * self.W_SHARE +
            engagement.get("favorites", 0) * self.W_SHARE +
            engagement.get("coins", 0) * self.W_SHARE +
            engagement.get("danmaku", 0) * self.W_DANMAKU +
            engagement.get("views", 0) * self.W_VIEW
        )

    def _convert_to_query_result(
        self,
        row: Dict[str, Any],
        table_name: str,
    ) -> QueryResult:
        """将原始记录转换为QueryResult对象"""
        config = self.TABLE_CONFIGS.get(table_name, {})

        # 获取内容
        title_field = config.get("title_field", "title")
        content = row.get(title_field) or row.get("content") or row.get("desc") or ""

        # 获取作者
        author_field = config.get("author_field", "nickname")
        author = row.get(author_field)

        # 获取URL
        url_field = config.get("url_field", "url")
        url = row.get(url_field)

        # 获取时间
        time_field = config.get("time_field", "create_time")
        publish_time = self._to_datetime(row.get(time_field))

        # 获取互动数据
        engagement = self._extract_engagement(row, config)

        # 计算热度
        hotness_score = self._calculate_hotness(engagement)

        return QueryResult(
            platform=config.get("platform", table_name.split("_")[0]),
            content_type=config.get("type", "content"),
            title_or_content=content if content else "",
            author_nickname=author,
            url=url,
            publish_time=publish_time,
            engagement=engagement,
            source_keyword=row.get("source_keyword"),
            hotness_score=hotness_score,
            source_table=table_name,
        )

    def _execute_query(
        self,
        table_name: str,
        keyword: Optional[str] = None,
        search_fields: Optional[List[str]] = None,
        time_field: Optional[str] = None,
        start_time: Optional[datetime] = None,
        end_time: Optional[datetime] = None,
        limit: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        """执行飞书表格查询（同步封装）"""
        try:
            loop = asyncio.get_event_loop()
            if loop.is_closed():
                loop = asyncio.new_event_loop()
                asyncio.set_event_loop(loop)
        except RuntimeError:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)

        async def _query():
            # 构建筛选条件
            conditions = []

            # 关键词搜索条件（OR逻辑）
            if keyword and search_fields:
                for field in search_fields:
                    conditions.append(
                        self.adapter.filter_converter.convert_simple_condition(
                            field=field,
                            operator="LIKE",
                            value=keyword,
                        )
                    )
                return await self.adapter.fetch_records(
                    table_name=table_name,
                    filter_conditions=conditions,
                    filter_conjunction="or",
                    limit=limit,
                )

            # 时间范围条件
            if time_field and start_time and end_time:
                return await self.adapter.search_by_time_range(
                    table_name=table_name,
                    time_field=time_field,
                    start_time=start_time,
                    end_time=end_time,
                    limit=limit,
                )

            # 无条件查询
            return await self.adapter.fetch_records(
                table_name=table_name,
                limit=limit,
            )

        try:
            return loop.run_until_complete(_query())
        except Exception as e:
            logger.exception(f"飞书查询时发生错误: {e}")
            return []

    # ================== 核心工具方法（与原MediaCrawlerDB完全一致的接口） ====================

    def search_hot_content(
        self,
        time_period: Literal["24h", "week", "year"] = "week",
        limit: int = 50,
    ) -> DBResponse:
        """
        【工具】查找热点内容: 获取最近一段时间内综合热度最高的内容。

        Args:
            time_period (Literal['24h', 'week', 'year']): 时间范围，默认为 'week'。
            limit (int): 返回结果的最大数量，默认为 50。

        Returns:
            DBResponse: 包含按综合热度排序后的内容列表。
        """
        params_for_log = {"time_period": time_period, "limit": limit}
        logger.info(f"--- TOOL: 查找热点内容 (params: {params_for_log}) ---")

        now = datetime.now()
        start_time = now - timedelta(days={"24h": 1, "week": 7}.get(time_period, 365))

        # 热点内容表列表（不包括评论表）
        hot_tables = [
            "bilibili_video", "douyin_aweme", "weibo_note",
            "xhs_note", "kuaishou_video", "zhihu_content",
        ]

        all_results = []

        for table in hot_tables:
            config = self.TABLE_CONFIGS.get(table, {})
            time_field = config.get("time_field", "create_time")

            raw_results = self._execute_query(
                table_name=table,
                time_field=time_field,
                start_time=start_time,
                end_time=now,
                limit=limit,
            )

            for row in raw_results:
                result = self._convert_to_query_result(row, table)
                all_results.append(result)

        # 按热度排序
        all_results.sort(key=lambda x: x.hotness_score, reverse=True)
        all_results = all_results[:limit]

        return DBResponse(
            "search_hot_content",
            params_for_log,
            results=all_results,
            results_count=len(all_results),
        )

    def search_topic_globally(
        self,
        topic: str,
        limit_per_table: int = 100,
    ) -> DBResponse:
        """
        【工具】全局话题搜索: 在数据库中（内容、评论、标签、来源关键字）全面搜索指定话题。

        Args:
            topic (str): 要搜索的话题关键词。
            limit_per_table (int): 从每个相关表中返回的最大记录数，默认为 100。

        Returns:
            DBResponse: 包含所有匹配结果的聚合列表。
        """
        params_for_log = {"topic": topic, "limit_per_table": limit_per_table}
        logger.info(f"--- TOOL: 全局话题搜索 (params: {params_for_log}) ---")

        all_results = []

        for table_name, config in self.TABLE_CONFIGS.items():
            search_fields = config.get("content_fields", ["content"])

            raw_results = self._execute_query(
                table_name=table_name,
                keyword=topic,
                search_fields=search_fields,
                limit=limit_per_table,
            )

            for row in raw_results:
                result = self._convert_to_query_result(row, table_name)
                all_results.append(result)

        return DBResponse(
            "search_topic_globally",
            params_for_log,
            results=all_results,
            results_count=len(all_results),
        )

    def search_topic_by_date(
        self,
        topic: str,
        start_date: str,
        end_date: str,
        limit_per_table: int = 100,
    ) -> DBResponse:
        """
        【工具】按日期搜索话题: 在明确的历史时间段内，搜索与特定话题相关的内容。

        Args:
            topic (str): 要搜索的话题关键词。
            start_date (str): 开始日期，格式 'YYYY-MM-DD'。
            end_date (str): 结束日期，格式 'YYYY-MM-DD'。
            limit_per_table (int): 从每个相关表中返回的最大记录数，默认为 100。

        Returns:
            DBResponse: 包含在指定日期范围内找到的结果的聚合列表。
        """
        params_for_log = {
            "topic": topic,
            "start_date": start_date,
            "end_date": end_date,
            "limit_per_table": limit_per_table,
        }
        logger.info(f"--- TOOL: 按日期搜索话题 (params: {params_for_log}) ---")

        try:
            start_dt = datetime.strptime(start_date, "%Y-%m-%d")
            end_dt = datetime.strptime(end_date, "%Y-%m-%d") + timedelta(days=1)
        except ValueError:
            return DBResponse(
                "search_topic_by_date",
                params_for_log,
                error_message="日期格式错误，请使用 'YYYY-MM-DD' 格式。",
            )

        # 搜索配置（不包括评论表，与原版一致）
        search_tables = [
            "bilibili_video", "douyin_aweme", "kuaishou_video",
            "weibo_note", "xhs_note", "zhihu_content", "tieba_note", "daily_news",
        ]

        all_results = []

        for table_name in search_tables:
            config = self.TABLE_CONFIGS.get(table_name, {})
            search_fields = config.get("content_fields", ["content"])

            # 先按关键词搜索，再在结果中过滤时间
            raw_results = self._execute_query(
                table_name=table_name,
                keyword=topic,
                search_fields=search_fields,
                limit=limit_per_table,
            )

            for row in raw_results:
                result = self._convert_to_query_result(row, table_name)
                # 时间过滤
                if result.publish_time:
                    if start_dt <= result.publish_time < end_dt:
                        all_results.append(result)
                else:
                    all_results.append(result)

        return DBResponse(
            "search_topic_by_date",
            params_for_log,
            results=all_results,
            results_count=len(all_results),
        )

    def get_comments_for_topic(
        self,
        topic: str,
        limit: int = 500,
    ) -> DBResponse:
        """
        【工具】获取话题评论: 专门搜索并返回所有平台中与特定话题相关的公众评论数据。

        Args:
            topic (str): 要搜索的话题关键词。
            limit (int): 返回评论的总数量上限，默认为 500。

        Returns:
            DBResponse: 包含匹配的评论列表。
        """
        params_for_log = {"topic": topic, "limit": limit}
        logger.info(f"--- TOOL: 获取话题评论 (params: {params_for_log}) ---")

        comment_tables = [
            "bilibili_video_comment", "douyin_aweme_comment",
            "kuaishou_video_comment", "weibo_note_comment",
            "xhs_note_comment", "zhihu_comment", "tieba_comment",
        ]

        all_results = []
        limit_per_table = limit // len(comment_tables) + 1

        for table_name in comment_tables:
            config = self.TABLE_CONFIGS.get(table_name, {})
            search_fields = config.get("content_fields", ["content"])

            raw_results = self._execute_query(
                table_name=table_name,
                keyword=topic,
                search_fields=search_fields,
                limit=limit_per_table,
            )

            for row in raw_results:
                result = self._convert_to_query_result(row, table_name)
                all_results.append(result)

        # 按时间排序并限制数量
        all_results.sort(
            key=lambda x: x.publish_time or datetime.min,
            reverse=True,
        )
        all_results = all_results[:limit]

        return DBResponse(
            "get_comments_for_topic",
            params_for_log,
            results=all_results,
            results_count=len(all_results),
        )

    def search_topic_on_platform(
        self,
        platform: Literal["bilibili", "weibo", "douyin", "kuaishou", "xhs", "zhihu", "tieba"],
        topic: str,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        limit: int = 20,
    ) -> DBResponse:
        """
        【工具】平台定向搜索: 在指定的单个社交媒体平台上搜索特定话题。

        Args:
            platform (Literal['bilibili', ...]): 要搜索的平台，必须是七个支持的平台之一。
            topic (str): 要搜索的话题关键词。
            start_date (Optional[str]): 开始日期，格式 'YYYY-MM-DD'。默认为None。
            end_date (Optional[str]): 结束日期，格式 'YYYY-MM-DD'。默认为None。
            limit (int): 返回结果的最大数量，默认为 20。

        Returns:
            DBResponse: 包含在该平台找到的结果列表。
        """
        params_for_log = {
            "platform": platform,
            "topic": topic,
            "start_date": start_date,
            "end_date": end_date,
            "limit": limit,
        }
        logger.info(f"--- TOOL: 平台定向搜索 (params: {params_for_log}) ---")

        if platform not in self.PLATFORM_TABLES:
            return DBResponse(
                "search_topic_on_platform",
                params_for_log,
                error_message=f"不支持的平台: {platform}",
            )

        # 解析日期范围
        start_dt, end_dt = None, None
        if start_date and end_date:
            try:
                start_dt = datetime.strptime(start_date, "%Y-%m-%d")
                end_dt = datetime.strptime(end_date, "%Y-%m-%d") + timedelta(days=1)
            except ValueError:
                return DBResponse(
                    "search_topic_on_platform",
                    params_for_log,
                    error_message="日期格式错误，请使用 'YYYY-MM-DD' 格式。",
                )

        platform_tables = self.PLATFORM_TABLES[platform]
        all_results = []

        for table_name in platform_tables:
            config = self.TABLE_CONFIGS.get(table_name, {})
            search_fields = config.get("content_fields", ["content"])

            raw_results = self._execute_query(
                table_name=table_name,
                keyword=topic,
                search_fields=search_fields,
                limit=limit,
            )

            for row in raw_results:
                result = self._convert_to_query_result(row, table_name)

                # 时间过滤
                if start_dt and end_dt and result.publish_time:
                    if not (start_dt <= result.publish_time < end_dt):
                        continue

                all_results.append(result)

        return DBResponse(
            "search_topic_on_platform",
            params_for_log,
            results=all_results,
            results_count=len(all_results),
        )


# --- 3. 测试与使用示例 ---

def print_response_summary(response: DBResponse):
    """简化的打印函数，用于展示测试结果"""
    if response.error_message:
        logger.info(f"工具 '{response.tool_name}' 执行出错: {response.error_message}")
        return

    params_str = ", ".join(f"{k}='{v}'" for k, v in response.parameters.items())
    logger.info(f"查询: 工具='{response.tool_name}', 参数=[{params_str}]")
    logger.info(f"找到 {response.results_count} 条相关记录。")

    output_lines = []
    output_lines.append("==== 查询结果预览（最多前5条） ====")
    if response.results and len(response.results) > 0:
        for idx, res in enumerate(response.results[:5], 1):
            content_preview = (
                (res.title_or_content.replace("\n", " ")[:70] + "...")
                if res.title_or_content and len(res.title_or_content) > 70
                else (res.title_or_content or "")
            )
            author_str = res.author_nickname or "N/A"
            publish_time_str = (
                res.publish_time.strftime("%Y-%m-%d %H:%M")
                if res.publish_time
                else "N/A"
            )
            hotness_str = (
                f", hotness: {res.hotness_score:.2f}"
                if getattr(res, "hotness_score", 0) > 0
                else ""
            )
            engagement_dict = getattr(res, "engagement", {}) or {}
            engagement_str = ", ".join(
                f"{k}: {v}" for k, v in engagement_dict.items() if v
            )
            output_lines.append(
                f"{idx}. [{res.platform.upper()}/{res.content_type}] {content_preview}\n"
                f"   作者: {author_str} | 时间: {publish_time_str}"
                f"{hotness_str} | 源关键词: '{res.source_keyword or 'N/A'}'\n"
                f"   链接: {res.url or 'N/A'}\n"
                f"   互动数据: {{{engagement_str}}}"
            )
    else:
        output_lines.append("暂无相关内容。")
    output_lines.append("=" * 60)
    logger.info("\n".join(output_lines))


if __name__ == "__main__":
    try:
        db_agent_tools = FeishuMediaDB()
        logger.info("飞书数据库工具初始化成功，开始执行测试场景...\n")

        # 场景1: 查找过去一周综合热度最高的内容
        response1 = db_agent_tools.search_hot_content(time_period="week", limit=5)
        print_response_summary(response1)

        # 场景2: 查找过去24小时内综合热度最高的内容
        response2 = db_agent_tools.search_hot_content(time_period="24h", limit=5)
        print_response_summary(response2)

        # 场景3: 全局搜索"罗永浩"
        response3 = db_agent_tools.search_topic_globally(topic="罗永浩", limit_per_table=2)
        print_response_summary(response3)

        # 场景4: 在B站上精确搜索"论文"
        response4 = db_agent_tools.search_topic_on_platform(
            platform="bilibili", topic="论文", limit=5
        )
        print_response_summary(response4)

        # 场景5: 在微博上精确搜索 "许凯" 在特定一天内的内容
        response5 = db_agent_tools.search_topic_on_platform(
            platform="weibo",
            topic="许凯",
            start_date="2025-08-22",
            end_date="2025-08-22",
            limit=5,
        )
        print_response_summary(response5)

    except ValueError as e:
        logger.exception(f"初始化失败: {e}")
        logger.exception("请确保飞书相关的环境变量已正确设置。")
    except Exception as e:
        logger.exception(f"测试过程中发生未知错误: {e}")
