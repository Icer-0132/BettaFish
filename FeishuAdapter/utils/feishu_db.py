# -*- coding: utf-8 -*-
"""
飞书多维表格数据库适配层

此模块提供与原 InsightEngine/utils/db.py 相同接口的飞书实现，
使用飞书多维表格API替代SQL数据库操作。

主要功能：
- fetch_all: 执行查询并返回字典列表（兼容原接口）
- 字段映射：MySQL字段名 <-> 飞书字段名的转换
- 筛选条件转换：SQL WHERE子句 -> 飞书筛选表达式
"""

from __future__ import annotations
import asyncio
import re
from typing import Any, Dict, Iterable, List, Optional, Union
from datetime import datetime, date
from loguru import logger

from ..feishu_config import feishu_settings
from .feishu_client import get_feishu_client, FeishuClient


__all__ = [
    "fetch_all",
    "fetch_all_from_table",
    "FeishuDBAdapter",
]


class FieldMapper:
    """
    字段映射器

    处理MySQL字段名与飞书多维表格字段名之间的映射关系。
    飞书多维表格的字段名通常是中文，而代码中使用英文字段名。
    """

    # 默认字段映射（英文 -> 中文）
    # 可以根据实际飞书表结构进行调整
    DEFAULT_FIELD_MAPPING = {
        # 通用字段
        "id": "ID",
        "record_id": "record_id",
        "create_time": "创建时间",
        "add_ts": "添加时间",
        "last_modify_ts": "最后修改时间",
        "source_keyword": "来源关键词",

        # 视频/内容字段
        "title": "标题",
        "desc": "描述",
        "content": "内容",
        "content_text": "正文",
        "nickname": "作者昵称",
        "user_nickname": "用户昵称",
        "user_name": "用户名",

        # URL字段
        "video_url": "视频链接",
        "note_url": "笔记链接",
        "content_url": "内容链接",
        "aweme_url": "视频链接",
        "url": "链接",

        # 互动数据字段
        "liked_count": "点赞数",
        "like_count": "点赞数",
        "voteup_count": "赞同数",
        "comment_count": "评论数",
        "comments_count": "评论数",
        "video_comment": "评论数",
        "share_count": "分享数",
        "shared_count": "转发数",
        "video_share_count": "分享数",
        "collected_count": "收藏数",
        "video_favorite_count": "收藏数",
        "video_coin_count": "投币数",
        "video_danmaku": "弹幕数",
        "video_play_count": "播放量",
        "viewd_count": "观看数",
        "total_replay_num": "回复数",
        "sub_comment_count": "子评论数",
        "total_forwards": "转发数",
        "comment_like_count": "评论点赞数",

        # 时间字段
        "create_date_time": "发布时间",
        "time": "时间",
        "created_time": "创建时间",
        "publish_time": "发布时间",
        "crawl_date": "爬取日期",

        # 其他字段
        "tag_list": "标签列表",
    }

    def __init__(self, custom_mapping: Optional[Dict[str, str]] = None):
        """
        初始化字段映射器

        Args:
            custom_mapping: 自定义字段映射，会覆盖默认映射
        """
        self.mapping = self.DEFAULT_FIELD_MAPPING.copy()
        if custom_mapping:
            self.mapping.update(custom_mapping)
        # 创建反向映射
        self.reverse_mapping = {v: k for k, v in self.mapping.items()}

    def to_feishu(self, field_name: str) -> str:
        """将MySQL字段名转换为飞书字段名"""
        return self.mapping.get(field_name, field_name)

    def to_mysql(self, field_name: str) -> str:
        """将飞书字段名转换为MySQL字段名"""
        return self.reverse_mapping.get(field_name, field_name)

    def convert_record_to_mysql_format(self, record: Dict[str, Any]) -> Dict[str, Any]:
        """
        将飞书记录转换为MySQL格式

        Args:
            record: 飞书记录（fields字典）

        Returns:
            Dict: MySQL格式的记录
        """
        result = {}
        fields = record.get("fields", record)

        for feishu_name, value in fields.items():
            mysql_name = self.to_mysql(feishu_name)
            # 处理飞书特殊字段类型
            if isinstance(value, dict):
                # 处理链接类型
                if "link" in value:
                    value = value["link"]
                elif "text" in value:
                    value = value["text"]
            elif isinstance(value, list):
                # 处理多选/标签类型
                if value and isinstance(value[0], dict):
                    value = ", ".join([v.get("text", str(v)) for v in value])
                else:
                    value = ", ".join([str(v) for v in value])

            result[mysql_name] = value

        # 添加record_id
        if "record_id" in record:
            result["record_id"] = record["record_id"]

        return result


class FilterConverter:
    """
    筛选条件转换器

    将类SQL的筛选条件转换为飞书多维表格的筛选表达式格式。

    飞书筛选格式示例:
    {
        "conjunction": "and",
        "conditions": [
            {"field_name": "标题", "operator": "contains", "value": ["关键词"]},
            {"field_name": "创建时间", "operator": "isGreater", "value": [1234567890000]}
        ]
    }
    """

    # 操作符映射
    OPERATOR_MAPPING = {
        "=": "is",
        "!=": "isNot",
        ">": "isGreater",
        ">=": "isGreaterEqual",
        "<": "isLess",
        "<=": "isLessEqual",
        "LIKE": "contains",
        "IN": "is",
        "NOT IN": "isNot",
        "IS NULL": "isEmpty",
        "IS NOT NULL": "isNotEmpty",
    }

    def __init__(self, field_mapper: FieldMapper):
        self.field_mapper = field_mapper

    def convert_simple_condition(
        self,
        field: str,
        operator: str,
        value: Any,
    ) -> Dict[str, Any]:
        """
        转换单个筛选条件

        Args:
            field: 字段名（MySQL格式）
            operator: 操作符
            value: 值

        Returns:
            Dict: 飞书筛选条件
        """
        feishu_field = self.field_mapper.to_feishu(field)
        feishu_operator = self.OPERATOR_MAPPING.get(operator.upper(), "is")

        # 处理LIKE操作符的通配符
        if operator.upper() == "LIKE" and isinstance(value, str):
            value = value.replace("%", "").replace("_", "")

        # 值必须是列表格式
        if not isinstance(value, list):
            value = [value]

        return {
            "field_name": feishu_field,
            "operator": feishu_operator,
            "value": value,
        }

    def build_filter(
        self,
        conditions: List[Dict[str, Any]],
        conjunction: str = "and",
    ) -> Dict[str, Any]:
        """
        构建完整的筛选表达式

        Args:
            conditions: 条件列表
            conjunction: 连接词 ("and" 或 "or")

        Returns:
            Dict: 飞书筛选表达式
        """
        return {
            "conjunction": conjunction,
            "conditions": conditions,
        }


class FeishuDBAdapter:
    """
    飞书数据库适配器

    提供与原SQL数据库相似的查询接口，底层使用飞书多维表格API。
    """

    def __init__(
        self,
        app_token: Optional[str] = None,
        field_mapper: Optional[FieldMapper] = None,
    ):
        """
        初始化适配器

        Args:
            app_token: 飞书多维表格的App Token，默认从配置读取
            field_mapper: 字段映射器，默认使用标准映射
        """
        self.app_token = app_token or feishu_settings.FEISHU_BITABLE_APP_TOKEN
        self.client = get_feishu_client()
        self.field_mapper = field_mapper or FieldMapper()
        self.filter_converter = FilterConverter(self.field_mapper)
        self._table_id_cache = feishu_settings.get_table_id_mapping()

    def get_table_id(self, table_name: str) -> str:
        """
        获取表名对应的飞书Table ID

        Args:
            table_name: MySQL表名

        Returns:
            str: 飞书Table ID
        """
        table_id = self._table_id_cache.get(table_name)
        if not table_id:
            logger.warning(f"未找到表 '{table_name}' 对应的飞书Table ID")
        return table_id or ""

    async def fetch_records(
        self,
        table_name: str,
        filter_conditions: Optional[List[Dict[str, Any]]] = None,
        filter_conjunction: str = "and",
        sort_field: Optional[str] = None,
        sort_order: str = "DESC",
        limit: Optional[int] = None,
        fields: Optional[List[str]] = None,
    ) -> List[Dict[str, Any]]:
        """
        从飞书表格获取记录

        Args:
            table_name: 表名（MySQL格式）
            filter_conditions: 筛选条件列表
            filter_conjunction: 条件连接词
            sort_field: 排序字段（MySQL格式）
            sort_order: 排序顺序 ("ASC" 或 "DESC")
            limit: 返回记录数限制
            fields: 需要返回的字段列表（MySQL格式）

        Returns:
            List[Dict]: 记录列表（MySQL字段格式）
        """
        table_id = self.get_table_id(table_name)
        if not table_id:
            return []

        # 构建筛选表达式
        filter_expr = None
        if filter_conditions:
            filter_expr = self.filter_converter.build_filter(
                filter_conditions,
                filter_conjunction,
            )

        # 构建排序规则
        sort = None
        if sort_field:
            feishu_sort_field = self.field_mapper.to_feishu(sort_field)
            sort = [{"field_name": feishu_sort_field, "desc": sort_order.upper() == "DESC"}]

        # 转换字段名
        field_names = None
        if fields:
            field_names = [self.field_mapper.to_feishu(f) for f in fields]

        # 获取记录
        records = await self.client.fetch_all_records(
            app_token=self.app_token,
            table_id=table_id,
            filter_expr=filter_expr,
            sort=sort,
            field_names=field_names,
            max_records=limit,
        )

        # 转换为MySQL格式
        return [self.field_mapper.convert_record_to_mysql_format(r) for r in records]

    def fetch_records_sync(
        self,
        table_name: str,
        filter_conditions: Optional[List[Dict[str, Any]]] = None,
        filter_conjunction: str = "and",
        sort_field: Optional[str] = None,
        sort_order: str = "DESC",
        limit: Optional[int] = None,
        fields: Optional[List[str]] = None,
    ) -> List[Dict[str, Any]]:
        """同步版本的fetch_records"""
        try:
            loop = asyncio.get_event_loop()
            if loop.is_closed():
                loop = asyncio.new_event_loop()
                asyncio.set_event_loop(loop)
        except RuntimeError:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)

        return loop.run_until_complete(
            self.fetch_records(
                table_name=table_name,
                filter_conditions=filter_conditions,
                filter_conjunction=filter_conjunction,
                sort_field=sort_field,
                sort_order=sort_order,
                limit=limit,
                fields=fields,
            )
        )

    async def search_by_keyword(
        self,
        table_name: str,
        keyword: str,
        search_fields: List[str],
        limit: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        """
        按关键词搜索记录

        Args:
            table_name: 表名
            keyword: 搜索关键词
            search_fields: 要搜索的字段列表（MySQL格式）
            limit: 返回记录数限制

        Returns:
            List[Dict]: 匹配的记录列表
        """
        # 构建OR条件的筛选
        conditions = []
        for field in search_fields:
            conditions.append(
                self.filter_converter.convert_simple_condition(
                    field=field,
                    operator="LIKE",
                    value=keyword,
                )
            )

        return await self.fetch_records(
            table_name=table_name,
            filter_conditions=conditions,
            filter_conjunction="or",
            limit=limit,
        )

    async def search_by_time_range(
        self,
        table_name: str,
        time_field: str,
        start_time: Union[datetime, int, str],
        end_time: Union[datetime, int, str],
        additional_conditions: Optional[List[Dict[str, Any]]] = None,
        limit: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        """
        按时间范围搜索记录

        Args:
            table_name: 表名
            time_field: 时间字段名（MySQL格式）
            start_time: 开始时间
            end_time: 结束时间
            additional_conditions: 额外筛选条件
            limit: 返回记录数限制

        Returns:
            List[Dict]: 匹配的记录列表
        """
        # 转换时间格式为毫秒时间戳（飞书要求）
        def to_timestamp_ms(t):
            if isinstance(t, datetime):
                return int(t.timestamp() * 1000)
            elif isinstance(t, (int, float)):
                return int(t * 1000) if t < 1e12 else int(t)
            elif isinstance(t, str):
                dt = datetime.fromisoformat(t.replace("Z", "+00:00"))
                return int(dt.timestamp() * 1000)
            return t

        start_ms = to_timestamp_ms(start_time)
        end_ms = to_timestamp_ms(end_time)

        conditions = [
            self.filter_converter.convert_simple_condition(time_field, ">=", start_ms),
            self.filter_converter.convert_simple_condition(time_field, "<", end_ms),
        ]

        if additional_conditions:
            conditions.extend(additional_conditions)

        return await self.fetch_records(
            table_name=table_name,
            filter_conditions=conditions,
            filter_conjunction="and",
            sort_field=time_field,
            sort_order="DESC",
            limit=limit,
        )


# ================== 兼容原接口的全局函数 ====================

_adapter: Optional[FeishuDBAdapter] = None


def _get_adapter() -> FeishuDBAdapter:
    """获取全局适配器实例"""
    global _adapter
    if _adapter is None:
        _adapter = FeishuDBAdapter()
    return _adapter


async def fetch_all(
    query: str,
    params: Optional[Union[Iterable[Any], Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """
    兼容原db.py的fetch_all接口

    注意：此函数尝试解析SQL查询并转换为飞书API调用。
    对于复杂查询可能无法完全兼容。

    Args:
        query: SQL查询语句（会尝试解析）
        params: 查询参数

    Returns:
        List[Dict]: 查询结果
    """
    logger.warning(
        "fetch_all 正在使用飞书适配器，复杂SQL查询可能无法完全支持。"
        "建议直接使用 FeishuDBAdapter 的专用方法。"
    )

    adapter = _get_adapter()

    # 尝试简单解析SQL
    # 这是一个简化的实现，仅支持基本的SELECT语句
    table_match = re.search(r'FROM\s+[`"\']?(\w+)[`"\']?', query, re.IGNORECASE)
    if not table_match:
        logger.error("无法解析SQL查询中的表名")
        return []

    table_name = table_match.group(1)

    # 解析LIMIT
    limit = None
    limit_match = re.search(r'LIMIT\s+(\d+)', query, re.IGNORECASE)
    if limit_match:
        limit = int(limit_match.group(1))

    # 简单查询（无复杂WHERE条件）
    return await adapter.fetch_records(
        table_name=table_name,
        limit=limit,
    )


async def fetch_all_from_table(
    table_name: str,
    keyword: Optional[str] = None,
    search_fields: Optional[List[str]] = None,
    limit: Optional[int] = None,
) -> List[Dict[str, Any]]:
    """
    从指定表获取记录的便捷函数

    Args:
        table_name: 表名
        keyword: 搜索关键词（可选）
        search_fields: 搜索字段列表（可选）
        limit: 返回记录数限制

    Returns:
        List[Dict]: 记录列表
    """
    adapter = _get_adapter()

    if keyword and search_fields:
        return await adapter.search_by_keyword(
            table_name=table_name,
            keyword=keyword,
            search_fields=search_fields,
            limit=limit,
        )

    return await adapter.fetch_records(
        table_name=table_name,
        limit=limit,
    )
