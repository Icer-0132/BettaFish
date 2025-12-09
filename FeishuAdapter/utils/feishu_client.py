# -*- coding: utf-8 -*-
"""
飞书API客户端

此模块提供飞书开放平台API的HTTP请求封装，包括：
- 自动获取和刷新 Tenant Access Token
- 多维表格（Bitable）的CRUD操作
- 支持异步和同步两种调用方式

参考文档：https://open.feishu.cn/document/server-docs/docs/bitable-v1/bitable-overview
"""

from __future__ import annotations
import time
import asyncio
from typing import Any, Dict, List, Optional, Union
from datetime import datetime
import aiohttp
import requests
from loguru import logger

from ..feishu_config import feishu_settings


__all__ = [
    "FeishuClient",
    "get_feishu_client",
]


class FeishuClient:
    """
    飞书API客户端

    提供飞书开放平台的API调用能力，主要用于多维表格操作。
    支持自动管理 Access Token 的获取和刷新。
    """

    def __init__(
        self,
        app_id: Optional[str] = None,
        app_secret: Optional[str] = None,
        base_url: Optional[str] = None,
    ):
        """
        初始化飞书客户端

        Args:
            app_id: 飞书应用ID，默认从配置读取
            app_secret: 飞书应用密钥，默认从配置读取
            base_url: API基础URL，默认从配置读取
        """
        self.app_id = app_id or feishu_settings.FEISHU_APP_ID
        self.app_secret = app_secret or feishu_settings.FEISHU_APP_SECRET
        self.base_url = base_url or feishu_settings.FEISHU_BASE_URL

        self._tenant_access_token: Optional[str] = None
        self._token_expire_time: float = 0

        self._session: Optional[aiohttp.ClientSession] = None

    async def _get_session(self) -> aiohttp.ClientSession:
        """获取或创建 aiohttp session"""
        if self._session is None or self._session.closed:
            timeout = aiohttp.ClientTimeout(total=feishu_settings.FEISHU_REQUEST_TIMEOUT)
            self._session = aiohttp.ClientSession(timeout=timeout)
        return self._session

    async def close(self):
        """关闭客户端连接"""
        if self._session and not self._session.closed:
            await self._session.close()

    # ================== Token 管理 ====================

    async def _refresh_tenant_access_token(self) -> str:
        """
        获取或刷新 Tenant Access Token

        Returns:
            str: 有效的 access token
        """
        url = f"{self.base_url}/auth/v3/tenant_access_token/internal"
        payload = {
            "app_id": self.app_id,
            "app_secret": self.app_secret,
        }

        session = await self._get_session()
        async with session.post(url, json=payload) as response:
            data = await response.json()

            if data.get("code") != 0:
                error_msg = data.get("msg", "Unknown error")
                logger.error(f"获取飞书Token失败: {error_msg}")
                raise Exception(f"Failed to get Feishu token: {error_msg}")

            self._tenant_access_token = data.get("tenant_access_token")
            expire_in = data.get("expire", 7200)
            # 提前一段时间刷新
            self._token_expire_time = time.time() + expire_in - feishu_settings.FEISHU_TOKEN_EXPIRE_BUFFER

            logger.debug(f"飞书Token刷新成功，有效期: {expire_in}秒")
            return self._tenant_access_token

    async def _get_access_token(self) -> str:
        """获取有效的 Access Token，必要时自动刷新"""
        if self._tenant_access_token and time.time() < self._token_expire_time:
            return self._tenant_access_token
        return await self._refresh_tenant_access_token()

    def _get_headers(self, token: str) -> Dict[str, str]:
        """构建请求头"""
        return {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json; charset=utf-8",
        }

    # ================== 通用请求方法 ====================

    async def _request(
        self,
        method: str,
        endpoint: str,
        params: Optional[Dict[str, Any]] = None,
        json_data: Optional[Dict[str, Any]] = None,
        retry_count: int = 0,
    ) -> Dict[str, Any]:
        """
        发送API请求

        Args:
            method: HTTP方法 (GET, POST, PUT, DELETE)
            endpoint: API端点路径（不含base_url）
            params: URL查询参数
            json_data: 请求体JSON数据
            retry_count: 当前重试次数

        Returns:
            Dict: API响应数据
        """
        token = await self._get_access_token()
        headers = self._get_headers(token)
        url = f"{self.base_url}{endpoint}"

        session = await self._get_session()

        try:
            async with session.request(
                method=method,
                url=url,
                headers=headers,
                params=params,
                json=json_data,
            ) as response:
                data = await response.json()

                # 检查是否需要刷新Token
                if data.get("code") == 99991663:  # Token过期
                    if retry_count < feishu_settings.FEISHU_MAX_RETRIES:
                        self._tenant_access_token = None
                        return await self._request(method, endpoint, params, json_data, retry_count + 1)

                if data.get("code") != 0:
                    error_msg = data.get("msg", "Unknown error")
                    logger.warning(f"飞书API请求失败 [{endpoint}]: {error_msg}")

                return data

        except aiohttp.ClientError as e:
            if retry_count < feishu_settings.FEISHU_MAX_RETRIES:
                await asyncio.sleep(1 * (retry_count + 1))  # 指数退避
                return await self._request(method, endpoint, params, json_data, retry_count + 1)
            logger.exception(f"飞书API请求异常: {e}")
            raise

    # ================== 多维表格操作 ====================

    async def list_records(
        self,
        app_token: str,
        table_id: str,
        view_id: Optional[str] = None,
        filter_expr: Optional[str] = None,
        sort: Optional[List[Dict[str, str]]] = None,
        field_names: Optional[List[str]] = None,
        page_token: Optional[str] = None,
        page_size: int = 100,
    ) -> Dict[str, Any]:
        """
        获取多维表格记录列表

        Args:
            app_token: 多维表格的 App Token
            table_id: 数据表的 Table ID
            view_id: 视图ID（可选）
            filter_expr: 筛选条件表达式（参考飞书文档）
            sort: 排序规则列表
            field_names: 需要返回的字段名列表
            page_token: 分页标记
            page_size: 每页记录数（最大500）

        Returns:
            Dict: 包含 items, page_token, has_more 等字段的响应

        API文档: https://open.feishu.cn/document/server-docs/docs/bitable-v1/app-table-record/list
        """
        endpoint = f"/bitable/v1/apps/{app_token}/tables/{table_id}/records"

        params = {"page_size": min(page_size, 500)}
        if view_id:
            params["view_id"] = view_id
        if page_token:
            params["page_token"] = page_token

        # 构建请求体（用于高级查询）
        json_data = {}
        if filter_expr:
            json_data["filter"] = filter_expr
        if sort:
            json_data["sort"] = sort
        if field_names:
            json_data["field_names"] = field_names

        # 如果有请求体参数，使用POST方法的search接口
        if json_data:
            endpoint = f"/bitable/v1/apps/{app_token}/tables/{table_id}/records/search"
            return await self._request("POST", endpoint, params=params, json_data=json_data)

        return await self._request("GET", endpoint, params=params)

    async def search_records(
        self,
        app_token: str,
        table_id: str,
        filter_expr: Optional[str] = None,
        sort: Optional[List[Dict[str, str]]] = None,
        field_names: Optional[List[str]] = None,
        page_token: Optional[str] = None,
        page_size: int = 100,
    ) -> Dict[str, Any]:
        """
        搜索多维表格记录（支持复杂筛选）

        Args:
            app_token: 多维表格的 App Token
            table_id: 数据表的 Table ID
            filter_expr: 筛选条件表达式
            sort: 排序规则
            field_names: 需要返回的字段名列表
            page_token: 分页标记
            page_size: 每页记录数

        Returns:
            Dict: 搜索结果

        API文档: https://open.feishu.cn/document/server-docs/docs/bitable-v1/app-table-record/search
        """
        endpoint = f"/bitable/v1/apps/{app_token}/tables/{table_id}/records/search"

        params = {"page_size": min(page_size, 500)}
        if page_token:
            params["page_token"] = page_token

        json_data = {}
        if filter_expr:
            json_data["filter"] = filter_expr
        if sort:
            json_data["sort"] = sort
        if field_names:
            json_data["field_names"] = field_names

        return await self._request("POST", endpoint, params=params, json_data=json_data)

    async def get_record(
        self,
        app_token: str,
        table_id: str,
        record_id: str,
    ) -> Dict[str, Any]:
        """
        获取单条记录

        Args:
            app_token: 多维表格的 App Token
            table_id: 数据表的 Table ID
            record_id: 记录ID

        Returns:
            Dict: 记录详情
        """
        endpoint = f"/bitable/v1/apps/{app_token}/tables/{table_id}/records/{record_id}"
        return await self._request("GET", endpoint)

    async def create_records(
        self,
        app_token: str,
        table_id: str,
        records: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        """
        批量创建记录

        Args:
            app_token: 多维表格的 App Token
            table_id: 数据表的 Table ID
            records: 记录列表，每条记录是 {"fields": {...}} 格式

        Returns:
            Dict: 创建结果
        """
        endpoint = f"/bitable/v1/apps/{app_token}/tables/{table_id}/records/batch_create"
        json_data = {"records": records}
        return await self._request("POST", endpoint, json_data=json_data)

    async def update_records(
        self,
        app_token: str,
        table_id: str,
        records: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        """
        批量更新记录

        Args:
            app_token: 多维表格的 App Token
            table_id: 数据表的 Table ID
            records: 记录列表，每条记录是 {"record_id": "...", "fields": {...}} 格式

        Returns:
            Dict: 更新结果
        """
        endpoint = f"/bitable/v1/apps/{app_token}/tables/{table_id}/records/batch_update"
        json_data = {"records": records}
        return await self._request("POST", endpoint, json_data=json_data)

    async def delete_records(
        self,
        app_token: str,
        table_id: str,
        record_ids: List[str],
    ) -> Dict[str, Any]:
        """
        批量删除记录

        Args:
            app_token: 多维表格的 App Token
            table_id: 数据表的 Table ID
            record_ids: 要删除的记录ID列表

        Returns:
            Dict: 删除结果
        """
        endpoint = f"/bitable/v1/apps/{app_token}/tables/{table_id}/records/batch_delete"
        json_data = {"records": record_ids}
        return await self._request("POST", endpoint, json_data=json_data)

    # ================== 表结构操作 ====================

    async def list_tables(self, app_token: str) -> Dict[str, Any]:
        """
        获取多维表格中的所有数据表

        Args:
            app_token: 多维表格的 App Token

        Returns:
            Dict: 数据表列表
        """
        endpoint = f"/bitable/v1/apps/{app_token}/tables"
        return await self._request("GET", endpoint)

    async def list_fields(
        self,
        app_token: str,
        table_id: str,
    ) -> Dict[str, Any]:
        """
        获取数据表的字段列表

        Args:
            app_token: 多维表格的 App Token
            table_id: 数据表的 Table ID

        Returns:
            Dict: 字段列表
        """
        endpoint = f"/bitable/v1/apps/{app_token}/tables/{table_id}/fields"
        return await self._request("GET", endpoint)

    # ================== 辅助方法 ====================

    async def fetch_all_records(
        self,
        app_token: str,
        table_id: str,
        filter_expr: Optional[str] = None,
        sort: Optional[List[Dict[str, str]]] = None,
        field_names: Optional[List[str]] = None,
        max_records: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        """
        获取所有符合条件的记录（自动分页）

        Args:
            app_token: 多维表格的 App Token
            table_id: 数据表的 Table ID
            filter_expr: 筛选条件
            sort: 排序规则
            field_names: 需要返回的字段
            max_records: 最大记录数限制

        Returns:
            List[Dict]: 所有记录列表
        """
        all_records = []
        page_token = None
        page_size = feishu_settings.FEISHU_PAGE_SIZE

        while True:
            response = await self.search_records(
                app_token=app_token,
                table_id=table_id,
                filter_expr=filter_expr,
                sort=sort,
                field_names=field_names,
                page_token=page_token,
                page_size=page_size,
            )

            if response.get("code") != 0:
                logger.warning(f"获取记录失败: {response.get('msg')}")
                break

            data = response.get("data", {})
            items = data.get("items", [])
            all_records.extend(items)

            # 检查是否达到最大记录数
            if max_records and len(all_records) >= max_records:
                all_records = all_records[:max_records]
                break

            # 检查是否还有更多数据
            if not data.get("has_more"):
                break

            page_token = data.get("page_token")

        return all_records


# ================== 全局客户端实例 ====================

_client: Optional[FeishuClient] = None


def get_feishu_client() -> FeishuClient:
    """
    获取全局飞书客户端实例

    Returns:
        FeishuClient: 飞书客户端实例
    """
    global _client
    if _client is None:
        _client = FeishuClient()
    return _client


# ================== 同步封装（兼容原有代码） ====================

def _run_async(coro):
    """在同步环境中运行异步协程"""
    try:
        loop = asyncio.get_event_loop()
        if loop.is_closed():
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
    except RuntimeError:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

    return loop.run_until_complete(coro)


class FeishuClientSync:
    """
    飞书客户端同步封装

    为兼容原有同步代码提供的封装类
    """

    def __init__(self):
        self._async_client = get_feishu_client()

    def list_records(self, *args, **kwargs) -> Dict[str, Any]:
        return _run_async(self._async_client.list_records(*args, **kwargs))

    def search_records(self, *args, **kwargs) -> Dict[str, Any]:
        return _run_async(self._async_client.search_records(*args, **kwargs))

    def get_record(self, *args, **kwargs) -> Dict[str, Any]:
        return _run_async(self._async_client.get_record(*args, **kwargs))

    def create_records(self, *args, **kwargs) -> Dict[str, Any]:
        return _run_async(self._async_client.create_records(*args, **kwargs))

    def update_records(self, *args, **kwargs) -> Dict[str, Any]:
        return _run_async(self._async_client.update_records(*args, **kwargs))

    def delete_records(self, *args, **kwargs) -> Dict[str, Any]:
        return _run_async(self._async_client.delete_records(*args, **kwargs))

    def fetch_all_records(self, *args, **kwargs) -> List[Dict[str, Any]]:
        return _run_async(self._async_client.fetch_all_records(*args, **kwargs))
