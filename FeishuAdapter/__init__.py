# -*- coding: utf-8 -*-
"""
飞书适配器模块 (FeishuAdapter)

此模块提供飞书多维表格API的适配层，用于替代原有的MySQL数据库接口。
保持与原 InsightEngine 完全相同的接口，方便无缝切换。

使用方法:
---------
1. 配置环境变量（在 .env 文件中）:
   FEISHU_APP_ID=your_app_id
   FEISHU_APP_SECRET=your_app_secret
   FEISHU_BITABLE_APP_TOKEN=your_bitable_token
   FEISHU_TABLE_BILIBILI_VIDEO=table_id_1
   ... 其他表ID配置

2. 导入并使用:
   from FeishuAdapter import FeishuMediaDB

   db = FeishuMediaDB()
   response = db.search_hot_content(time_period='week', limit=10)
   for result in response.results:
       print(result.title_or_content)

模块结构:
---------
- feishu_config.py: 飞书API配置管理
- utils/
  - feishu_client.py: 飞书API HTTP客户端
  - feishu_db.py: 数据库适配层（替代原db.py）
- tools/
  - feishu_search.py: 查询工具集（替代原search.py）

接口对照:
---------
原接口 (InsightEngine)          | 飞书适配器 (FeishuAdapter)
-------------------------------|--------------------------------
MediaCrawlerDB                 | FeishuMediaDB
search_hot_content()           | search_hot_content()
search_topic_globally()        | search_topic_globally()
search_topic_by_date()         | search_topic_by_date()
get_comments_for_topic()       | get_comments_for_topic()
search_topic_on_platform()     | search_topic_on_platform()
"""

from .feishu_config import feishu_settings, FeishuSettings, reload_feishu_settings
from .tools.feishu_search import (
    FeishuMediaDB,
    QueryResult,
    DBResponse,
    print_response_summary,
)
from .utils.feishu_client import (
    FeishuClient,
    FeishuClientSync,
    get_feishu_client,
)
from .utils.feishu_db import (
    FeishuDBAdapter,
    FieldMapper,
    FilterConverter,
    fetch_all,
    fetch_all_from_table,
)


__all__ = [
    # 配置
    "feishu_settings",
    "FeishuSettings",
    "reload_feishu_settings",
    # 查询工具（主要使用）
    "FeishuMediaDB",
    "QueryResult",
    "DBResponse",
    "print_response_summary",
    # 底层客户端
    "FeishuClient",
    "FeishuClientSync",
    "get_feishu_client",
    # 数据库适配层
    "FeishuDBAdapter",
    "FieldMapper",
    "FilterConverter",
    "fetch_all",
    "fetch_all_from_table",
]

__version__ = "1.0.0"
