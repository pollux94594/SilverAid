"""
RAG检索模块 - FAISS向量数据库版 + LangChain BaseRetriever标准接口
专业标准实现：
- IndexFlatIP + normalize_embeddings = 真余弦相似度
- 批处理embedding
- 配置外置
- 标准logging
- LangChain BaseRetriever 接口
"""

import os
import json
import logging
from typing import List, Dict, Any, Optional
from datetime import datetime
from functools import lru_cache
from dotenv import load_dotenv

import requests
import faiss
import numpy as np

# LangChain 标准接口
from langchain_core.documents import Document
from langchain_core.retrievers import BaseRetriever
from langchain_core.callbacks import CallbackManagerForRetrieverRun

# ==================== 配置 ====================

load_dotenv()

EMBEDDING_API_URL = os.getenv(
    "EMBEDDING_API_URL", "https://api.siliconflow.cn/v1/embeddings"
)
EMBEDDING_API_KEY = os.getenv("EMBEDDING_API_KEY", "")
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "BAAI/bge-large-zh-v1.5")

DATA_DIR = os.getenv("DATA_DIR", "./data")
SEGMENTS_DIR = os.getenv("SEGMENTS_DIR", "./segments")
INDEX_FILE = os.path.join(DATA_DIR, "faiss_index.bin")
METADATA_FILE = os.path.join(DATA_DIR, "faiss_metadata.json")

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)


# ==================== Embedding服务 ====================


class EmbeddingService:
    """标准化Embedding服务 - 支持智能批次和进度回调"""

    MAX_CHUNK_SIZE = 50 * 1024  # 单次请求最大50KB
    MAX_TEXT_LENGTH = 8000  # 单个文本最大字符数
    SAFE_BATCH_SIZE = 8  # 安全批次大小

    # 模型维度映射
    MODEL_DIMENSIONS = {
        "BAAI/bge-large-zh-v1.5": 1024,
        "Qwen/Qwen3-Embedding-4B": 2560,
        "Qwen/Qwen3-Embedding-8B": 2560,
        "text-embedding-3-small": 1536,
        "text-embedding-3-large": 3072,
    }

    def __init__(self, api_url: str, api_key: str, model: str):
        self.api_url = api_url
        self.api_key = api_key
        self.model = model
        self._session = None
        self.progress_callback = None
        self._embedding_dim = None

    def get_embedding_dim(self) -> int:
        """获取当前模型的向量维度"""
        if self._embedding_dim is not None:
            return self._embedding_dim

        # 从已知模型中查找
        for model_name, dim in self.MODEL_DIMENSIONS.items():
            if model_name in self.model:
                self._embedding_dim = dim
                logger.info(f"使用模型 {self.model} 的维度: {dim}")
                return dim

        # 尝试从API获取维度
        try:
            test_text = "测试"
            emb = self._encode_single(test_text)
            self._embedding_dim = len(emb)
            logger.info(f"自动检测到向量维度: {self._embedding_dim}")
            return self._embedding_dim
        except Exception as e:
            logger.warning(f"无法自动检测维度，使用默认值1024: {e}")
            self._embedding_dim = 1024
            return self._embedding_dim

    @property
    def session(self) -> requests.Session:
        if self._session is None:
            self._session = requests.Session()
            self._session.headers.update(
                {
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                }
            )
        return self._session

    def set_progress_callback(self, callback):
        """设置进度回调函数 callback(current, total, message)"""
        self.progress_callback = callback

    def _truncate_text(self, text: str, max_length: int = None) -> str:
        """截断过长文本"""
        if max_length is None:
            max_length = self.MAX_TEXT_LENGTH
        if len(text) > max_length:
            return text[:max_length]
        return text

    def _split_by_size_limit(self, texts: List[str]) -> List[List[str]]:
        """
        根据请求大小限制将文本列表拆分成多个批次
        确保每个批次的总字符数不超过MAX_CHUNK_SIZE
        """
        batches = []
        current_batch = []
        current_size = 0

        for text in texts:
            text_len = len(text)
            # 如果单个文本就超过限制，先截断
            if text_len > self.MAX_TEXT_LENGTH:
                text = self._truncate_text(text)
                text_len = len(text)

            # 估算JSON请求体大小（按UTF-8，2字节/中文字符）
            estimated_size = text_len * 2

            # 如果加上这个文本会超过限制，且当前批次不为空，则开启新批次
            if current_size + estimated_size > self.MAX_CHUNK_SIZE and current_batch:
                batches.append(current_batch)
                current_batch = [text]
                current_size = estimated_size
            else:
                current_batch.append(text)
                current_size += estimated_size

        # 添加最后一个批次
        if current_batch:
            batches.append(current_batch)

        return batches

    def encode(self, texts: List[str], batch_size: int = 1) -> List[List[float]]:
        """
        批量获取文本向量嵌入（逐个处理，最稳定）

        Args:
            texts: 文本列表
            batch_size: 强制设为1，每次只处理1个

        Returns:
            向量列表
        """
        if not texts:
            return []

        all_embeddings = []
        total = len(texts)

        print(f"[Embedding] 开始编码，共 {total} 个文档", flush=True)

        for i, text in enumerate(texts, 1):
            text = self._truncate_text(text)

            try:
                embedding = self._encode_single(text)
                all_embeddings.append(embedding)

                pct = 100 * i / total
                if i % 10 == 0 or i == total or i == 1:
                    bar_len = 30
                    filled = int(bar_len * i / total)
                    bar = "=" * filled + "-" * (bar_len - filled)
                    print(
                        f"\r[Embedding] [{bar}] {i}/{total} ({pct:.1f}%)",
                        end="",
                        flush=True,
                    )
                    if i == total:
                        print()  # 换行

                if self.progress_callback:
                    self.progress_callback(
                        i, total, f"正在处理第 {i}/{total} 个文档..."
                    )

            except requests.RequestException as e:
                print(f"\n[ERROR] 第 {i} 个文档嵌入失败: {e}", flush=True)
                raise EmbeddingError(f"嵌入API错误 (第 {i} 个文档): {e}")

        print(f"[Embedding] OK! 共 {len(all_embeddings)} 个向量", flush=True)
        return all_embeddings

    def _encode_single(self, text: str, max_retries: int = 3) -> List[float]:
        """编码单个文本，带重试机制"""
        payload = {
            "model": self.model,
            "input": [text],
            "extra_body": {"normalize_embeddings": True},
        }

        for attempt in range(max_retries):
            try:
                response = self.session.post(self.api_url, json=payload, timeout=60)
                response.raise_for_status()
                result = response.json()
                return result["data"][0]["embedding"]

            except requests.RequestException as e:
                if attempt < max_retries - 1:
                    logger.warning(
                        f"单文本编码失败，重试 {attempt + 1}/{max_retries}: {e}"
                    )
                    import time

                    time.sleep(2 * (attempt + 1))
                else:
                    raise


class EmbeddingError(Exception):
    """嵌入服务错误"""

    pass


@lru_cache(maxsize=1)
def get_embedding_service() -> EmbeddingService:
    """获取Embedding服务单例"""
    return EmbeddingService(EMBEDDING_API_URL, EMBEDDING_API_KEY, EMBEDDING_MODEL)


def get_embedding(text: str) -> List[float]:
    """获取单个文本向量（兼容旧接口）"""
    embeddings = get_embedding_service().encode([text])
    return embeddings[0] if embeddings else []


# ==================== RAG知识库 ====================


class KnowledgeBase:
    """标准化RAG知识库"""

    def __init__(
        self,
        embedding_dim: int = None,
        index_file: str = INDEX_FILE,
        metadata_file: str = METADATA_FILE,
        segments_dir: str = SEGMENTS_DIR,
    ):
        self.documents: List[Dict[str, Any]] = []
        self.index: Optional[faiss.Index] = None
        self.index_file = index_file
        self.metadata_file = metadata_file
        self.segments_dir = segments_dir
        self._embedding_service = get_embedding_service()

        # 自动检测向量维度
        if embedding_dim is None:
            self.embedding_dim = self._embedding_service.get_embedding_dim()
        else:
            self.embedding_dim = embedding_dim

        self._ensure_dirs()
        self._load_or_build()

    def _ensure_dirs(self) -> None:
        """确保目录存在"""
        os.makedirs(os.path.dirname(self.index_file), exist_ok=True)
        os.makedirs(self.segments_dir, exist_ok=True)

    def _load_or_build(self) -> None:
        """加载或构建知识库"""
        if os.path.exists(self.index_file) and os.path.exists(self.metadata_file):
            logger.info("Loading FAISS index from disk...")
            self.index = faiss.read_index(self.index_file)
            with open(self.metadata_file, "r", encoding="utf-8") as f:
                metadata = json.load(f)
                self.documents = metadata.get("documents", [])
            logger.info(f"Loaded {len(self.documents)} documents")
        else:
            logger.info("Building index from segments...")
            self._build_from_segments()

    def _build_from_segments(self) -> None:
        """从segments目录构建知识库（支持.txt和.json文件）"""
        texts_by_file: List[Dict[str, str]] = []

        for filename in os.listdir(self.segments_dir):
            filepath = os.path.join(self.segments_dir, filename)

            # 支持 .txt 文件
            if filename.endswith(".txt"):
                with open(filepath, "r", encoding="utf-8") as f:
                    texts_by_file.append(
                        {"filename": filename, "content": f.read(), "format": "txt"}
                    )

            # 支持 .json 文件
            elif filename.endswith(".json"):
                try:
                    with open(filepath, "r", encoding="utf-8") as f:
                        data = json.load(f)

                    # 解析新的JSON格式（包含segments数组）
                    if "segments" in data and isinstance(data["segments"], list):
                        for segment in data["segments"]:
                            if isinstance(segment, dict) and "content" in segment:
                                case_type = segment.get(
                                    "type", filename.replace(".json", "")
                                )
                                content = segment.get("content", "")
                                keywords = segment.get("keywords", [])
                                case_id = segment.get("id", "")

                                # 构建带关键词的增强文本（用于向量检索）
                                keywords_str = ""
                                if keywords and isinstance(keywords, list):
                                    keywords_str = (
                                        " [关键词: " + ", ".join(keywords) + "]"
                                    )

                                full_content = f"{content}{keywords_str}"
                                texts_by_file.append(
                                    {
                                        "filename": filename,
                                        "content": full_content,
                                        "format": "json",
                                        "case_type": case_type,
                                        "case_id": case_id,
                                        "keywords": keywords,
                                    }
                                )
                    # 兼容旧的JSON格式（直接是数组）
                    elif isinstance(data, list):
                        for item in data:
                            if isinstance(item, dict):
                                case_type = item.get(
                                    "type", filename.replace(".json", "")
                                )
                                content = item.get("content", "")
                                keywords = item.get("keywords", [])

                                keywords_str = ""
                                if keywords and isinstance(keywords, list):
                                    keywords_str = (
                                        " [关键词: " + ", ".join(keywords) + "]"
                                    )

                                full_content = f"{content}{keywords_str}"
                                texts_by_file.append(
                                    {
                                        "filename": filename,
                                        "content": full_content,
                                        "format": "json",
                                        "case_type": case_type,
                                    }
                                )
                    else:
                        logger.warning(f"JSON文件格式不支持: {filename}")

                except json.JSONDecodeError as e:
                    logger.error(f"JSON解析失败 {filename}: {e}")
                except Exception as e:
                    logger.error(f"处理JSON文件出错 {filename}: {e}")

        if not texts_by_file:
            logger.warning("No segment files found")
            self._create_empty_index()
            return

        self._parse_and_index(texts_by_file)
        self._save()

    def _parse_and_index(self, texts: List[Dict[str, str]]) -> None:
        """解析文本并构建索引（支持.txt和.json格式）"""
        self.documents = []

        for item in texts:
            content = item["content"]
            filename = item.get("filename", "未知")
            file_format = item.get("format", "txt")
            case_type_from_json = item.get("case_type", None)

            # JSON格式：直接使用已解析的case_type，保留完整字段
            if file_format == "json" and case_type_from_json:
                if len(content) >= 20:
                    case_id = item.get("case_id", "")
                    keywords = item.get("keywords", [])
                    self._add_document(content, case_type_from_json, case_id, keywords)
                continue

            # TXT格式：按行解析
            lines = content.split("\n")
            current_case: Optional[str] = None
            current_text: List[str] = []
            is_new_format = False

            for line in lines:
                line = line.strip()
                if not line:
                    continue

                if (
                    line.startswith("===")
                    or line.startswith("【")
                    or line.startswith("[段落")
                ):
                    continue

                if line.startswith("案例") and ("：" in line or ":" in line):
                    if current_case and current_text:
                        doc_text = "\n".join(current_text)
                        if len(doc_text) >= 20:
                            self._add_document(doc_text, current_case)

                    sep = "：" if "：" in line else ":"
                    current_case = line.split(sep)[0]
                    current_text = [line]
                    is_new_format = False

                elif line.startswith("【") and "】" in line:
                    if current_case and current_text:
                        doc_text = "\n".join(current_text)
                        if len(doc_text) >= 20:
                            self._add_document(doc_text, current_case)

                    current_case = line.strip("【】").split("】")[0]
                    current_text = [line]
                    is_new_format = False

                elif line and not line.startswith("**") and not line.startswith("http"):
                    if current_case is None:
                        current_case = filename.replace(".txt", "").replace(".json", "")
                        current_text = []
                        is_new_format = True

                    if current_case:
                        current_text.append(line)

            if current_case and current_text:
                doc_text = "\n".join(current_text)
                if len(doc_text) >= 20:
                    self._add_document(doc_text, current_case)

        self._create_index()

    def _add_document(
        self, text: str, case_type: str, case_id: str = None, keywords: list = None
    ) -> None:
        """添加文档到知识库"""
        doc = {
            "text": text,
            "type": case_type,
            "created_at": datetime.now().isoformat(),
        }
        if case_id:
            doc["id"] = case_id
        if keywords:
            doc["keywords"] = keywords
        self.documents.append(doc)

    def _create_index(self) -> None:
        """创建FAISS索引（使用内积索引，真余弦相似度）- 逐个处理"""
        if not self.documents:
            self._create_empty_index()
            return

        logger.info(f"开始创建索引，共 {len(self.documents)} 个文档（逐个处理）...")
        logger.info(
            f"模型: {self._embedding_service.model}, 向量维度: {self.embedding_dim}"
        )

        texts = [doc["text"] for doc in self.documents]

        try:
            embeddings = self._embedding_service.encode(texts, batch_size=1)
            embeddings_array = np.array(embeddings).astype("float32")

            self.index = faiss.IndexFlatIP(self.embedding_dim)
            self.index.add(embeddings_array)
            logger.info(f"FAISS索引创建完成，共 {self.index.ntotal} 个向量")
        except Exception as e:
            logger.error(f"Index creation failed: {e}")
            raise

    async def rebuild_async(self) -> Dict[str, Any]:
        """异步重建索引（带进度返回）"""
        logger.info("Async rebuilding knowledge base...")
        self.documents = []
        self.index = None

        texts_by_file: List[Dict[str, str]] = []

        for filename in os.listdir(self.segments_dir):
            if not filename.endswith(".txt"):
                continue
            filepath = os.path.join(self.segments_dir, filename)
            with open(filepath, "r", encoding="utf-8") as f:
                texts_by_file.append({"filename": filename, "content": f.read()})

        if not texts_by_file:
            logger.warning("No segment files found")
            self._create_empty_index()
            return {"status": "completed", "count": 0, "message": "没有找到文件"}

        self._parse_and_index(texts_by_file)
        self._save()

        return {
            "status": "completed",
            "count": self.count(),
            "message": f"索引重建完成，共 {self.count()} 条知识",
        }

    def _create_empty_index(self) -> None:
        """创建空索引"""
        self.index = faiss.IndexFlatIP(self.embedding_dim)
        logger.info("Created empty index")

    def _save(self) -> None:
        """保存知识库到文件"""
        faiss.write_index(self.index, self.index_file)

        metadata = {
            "documents": self.documents,
            "embedding_dim": self.embedding_dim,
            "updated_at": datetime.now().isoformat(),
        }
        with open(self.metadata_file, "w", encoding="utf-8") as f:
            json.dump(metadata, f, ensure_ascii=False, indent=2)

        logger.info(f"Knowledge base saved: {len(self.documents)} documents")

    def search(self, query: str, top_k: int = 3) -> List[Dict[str, Any]]:
        """
        搜索相关知识

        Args:
            query: 查询文本
            top_k: 返回数量

        Returns:
            相关文档列表（已按相似度降序排列）
        """
        if not self.index or self.index.ntotal == 0:
            return []

        query_embedding = self._embedding_service.encode([query])
        if not query_embedding:
            return []

        query_vector = np.array(query_embedding).astype("float32")
        k = min(top_k, self.index.ntotal)

        # IndexFlatIP返回的即为余弦相似度（已normalize）
        similarities, indices = self.index.search(query_vector, k)

        results = []
        for i, idx in enumerate(indices[0]):
            if 0 <= idx < len(self.documents):
                doc = self.documents[idx]
                similarity = float(similarities[0][i])
                # 过滤低相似度结果
                if similarity > 0.3:
                    results.append(
                        {
                            "text": doc["text"],
                            "type": doc["type"],
                            "similarity": similarity,
                        }
                    )

        return results

    def rebuild(self) -> None:
        """重新构建知识库"""
        logger.info("Rebuilding knowledge base...")
        self.documents = []
        self.index = None
        self._build_from_segments()

    def add_content(self, text: str, content_type: str) -> None:
        """添加新内容"""
        self._add_document(text, content_type)

        emb = self._embedding_service.encode([text])
        if emb:
            emb_array = np.array(emb).astype("float32")
            self.index.add(emb_array)
            self._save()

    def count(self) -> int:
        """返回知识库文档数量"""
        return len(self.documents)


# ==================== 个人信息库 ====================


class PersonalInfoStore:
    """个人信息存储"""

    def __init__(self, data_file: Optional[str] = None):
        data_dir = os.path.dirname(
            data_file or os.path.join(DATA_DIR, "personal_info.json")
        )
        os.makedirs(data_dir, exist_ok=True)
        self.data_file = data_file or os.path.join(DATA_DIR, "personal_info.json")
        self._data: Dict[str, Dict[str, str]] = {}
        self._load()

    def _load(self) -> None:
        """加载数据"""
        if os.path.exists(self.data_file):
            try:
                with open(self.data_file, "r", encoding="utf-8") as f:
                    self._data = json.load(f)
            except (json.JSONDecodeError, IOError) as e:
                logger.warning(f"Failed to load personal info: {e}")
                self._data = {}

    def _save(self) -> None:
        """保存数据"""
        try:
            with open(self.data_file, "w", encoding="utf-8") as f:
                json.dump(self._data, f, ensure_ascii=False, indent=2)
        except IOError as e:
            logger.error(f"Failed to save personal info: {e}")

    def get(self, user_id: str, info_type: Optional[str] = None) -> Any:
        """获取用户信息"""
        user_info = self._data.get(user_id, {})
        if info_type:
            return user_info.get(info_type)
        return user_info

    def set(self, user_id: str, info_type: str, content: str) -> None:
        """设置用户信息"""
        if user_id not in self._data:
            self._data[user_id] = {}
        self._data[user_id][info_type] = content
        self._save()

    def delete(self, user_id: str, info_type: Optional[str] = None) -> None:
        """删除用户信息"""
        if user_id in self._data:
            if info_type:
                self._data[user_id].pop(info_type, None)
            else:
                self._data.pop(user_id)
            self._save()

    def get_all(self, user_id: str) -> Dict[str, str]:
        """获取用户所有信息"""
        return self._data.get(user_id, {})


# ==================== LangChain BaseRetriever 实现 ====================


class FAISSRetriever(BaseRetriever):
    """
    LangChain 标准 BaseRetriever 实现

    将 FAISS 知识库封装为 LangChain 标准检索器，
    支持在 LCEL 链中直接使用。
    """

    # Pydantic 字段定义
    knowledge_base: Any  # FAISS 知识库实例
    top_k: int = 3
    min_similarity: float = 0.3

    def _get_relevant_documents(
        self, query: str, *, run_manager: CallbackManagerForRetrieverRun = None
    ) -> List[Document]:
        """
        获取相关文档（同步版本）

        Args:
            query: 查询文本

        Returns:
            相关文档列表（LangChain Document）
        """
        # 使用知识库搜索
        results = self.knowledge_base.search(query, top_k=self.top_k)

        # 转换为 LangChain Document
        documents = []
        for r in results:
            # 过滤低相似度
            if r.get("similarity", 0) < self.min_similarity:
                continue

            doc = Document(
                page_content=r.get("text", ""),
                metadata={
                    "type": r.get("type", "unknown"),
                    "similarity": r.get("similarity", 0),
                },
            )
            documents.append(doc)

        return documents

    async def _aget_relevant_documents(
        self, query: str, run_manager: Optional[CallbackManagerForRetrieverRun] = None
    ) -> List[Document]:
        """
        获取相关文档（异步版本）

        Args:
            query: 查询文本
            run_manager: 回调管理器

        Returns:
            相关文档列表（LangChain Document）
        """
        import asyncio

        # 在线程池中执行同步搜索
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, self._get_relevant_documents, query)


# ==================== 全局实例（线程安全单例） ====================
import threading

_knowledge_base: Optional["KnowledgeBase"] = None
_personal_store: Optional["PersonalInfoStore"] = None
_faiss_retriever: Optional["FAISSRetriever"] = None
_kb_lock = threading.Lock()
_ps_lock = threading.Lock()
_fr_lock = threading.Lock()


def get_knowledge_base() -> KnowledgeBase:
    """获取知识库单例（线程安全）"""
    global _knowledge_base
    if _knowledge_base is None:
        with _kb_lock:
            if _knowledge_base is None:
                _knowledge_base = KnowledgeBase()
    return _knowledge_base


def get_personal_store() -> PersonalInfoStore:
    """获取个人信息存储单例（线程安全）"""
    global _personal_store
    if _personal_store is None:
        with _ps_lock:
            if _personal_store is None:
                _personal_store = PersonalInfoStore()
    return _personal_store


def get_faiss_retriever(top_k: int = 3, min_similarity: float = 0.3) -> FAISSRetriever:
    """
    获取 FAISS 检索器单例（LangChain 标准接口，线程安全）

    Args:
        top_k: 返回的最大文档数
        min_similarity: 最小相似度阈值

    Returns:
        FAISSRetriever 实例
    """
    global _faiss_retriever
    if _faiss_retriever is None:
        with _fr_lock:
            if _faiss_retriever is None:
                kb = get_knowledge_base()
                _faiss_retriever = FAISSRetriever(
                    knowledge_base=kb, top_k=top_k, min_similarity=min_similarity
                )
    return _faiss_retriever


# ==================== 测试 ====================


def test_rag() -> None:
    """测试RAG模块"""
    logger.info("=" * 60)
    logger.info("RAG Module Test")
    logger.info("=" * 60)

    kb = get_knowledge_base()
    logger.info(f"Knowledge base document count: {kb.count()}")

    test_queries = [
        "有人让我刷单赚钱，能信吗？",
        "接到电话说我中了大奖",
        "有人冒充公安让我转账",
    ]

    logger.info("Search tests (KnowledgeBase):")
    for query in test_queries:
        logger.info(f"\nQuery: {query}")
        results = kb.search(query, top_k=2)
        for i, r in enumerate(results, 1):
            logger.info(f"  {i}. [{r['type'][:15]}] Similarity: {r['similarity']:.3f}")

    # 测试 LangChain BaseRetriever 接口
    logger.info("\n" + "=" * 60)
    logger.info("Test FAISSRetriever (LangChain BaseRetriever):")
    retriever = get_faiss_retriever(top_k=2)

    for query in test_queries:
        logger.info(f"\nQuery: {query}")
        docs = retriever.invoke(query)
        for i, doc in enumerate(docs, 1):
            logger.info(
                f"  {i}. [{doc.metadata.get('type', 'N/A')[:15]}] Similarity: {doc.metadata.get('similarity', 0):.3f}"
            )
            logger.info(f"     Content: {doc.page_content[:50]}...")

    logger.info("\nPersonal info test:")
    store = get_personal_store()
    store.set("test_user", "name", "Zhang Daye")
    store.set("test_user", "age", "65")
    logger.info(f"Name: {store.get('test_user', 'name')}")
    logger.info(f"All info: {store.get_all('test_user')}")


if __name__ == "__main__":
    test_rag()
