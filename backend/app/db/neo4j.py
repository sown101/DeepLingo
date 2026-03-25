from neo4j import GraphDatabase
from app.core.config import settings
import logging

logger = logging.getLogger(__name__)

class Neo4jClient:
    _instance = None
    _driver = None
    
    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance
    
    def __init__(self):
        if self._driver is None:
            self._initialize_driver()
    
    def _initialize_driver(self):
        """Initialize Neo4j driver"""
        try:
            if settings.NEO4J_URI and settings.NEO4J_PASSWORD:
                self._driver = GraphDatabase.driver(
                    settings.NEO4J_URI,
                    auth=(settings.NEO4J_USER, settings.NEO4J_PASSWORD)
                )
                # Test connection
                with self._driver.session() as session:
                    session.run("RETURN 1")
                logger.info("✅ Neo4j connected successfully")
            else:
                logger.warning("⚠️ Neo4j credentials not configured")
        except Exception as e:
            logger.error(f"❌ Neo4j connection failed: {e}")
    
    @property
    def driver(self):
        return self._driver
    
    def close(self):
        if self._driver:
            self._driver.close()
    
    def is_connected(self) -> bool:
        return self._driver is not None

# Singleton instance
neo4j_client = Neo4jClient()
neo4j_driver = neo4j_client.driver