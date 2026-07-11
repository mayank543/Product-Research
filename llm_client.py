import os
import json
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("llm_client")

class LLMClient:
    """Provider-agnostic LLM Client interface with automatic key rotation."""
    def __init__(self, provider="gemini", model_name="gemini-3.5-flash"):
        self.provider = provider
        self.model_name = model_name
        self.client = None
        self.current_key_idx = 0
        
        # List of API keys for rotation, loaded from environment
        self.api_keys = []
        env_keys = os.environ.get("GEMINI_API_KEYS")
        if env_keys:
            self.api_keys = [k.strip() for k in env_keys.replace(",", " ").split() if k.strip()]
            
        # Fallback to single GEMINI_API_KEY
        env_key = os.environ.get("GEMINI_API_KEY")
        if env_key and env_key not in self.api_keys:
            self.api_keys.insert(0, env_key)
            
        if not self.api_keys:
            raise ValueError("Configuration Error: No Gemini API keys found in the environment. Please set GEMINI_API_KEYS or GEMINI_API_KEY in your .env file.")
        
        self._init_client()

    def _init_client(self):
        from google import genai
        if self.provider == "gemini":
            key = self.api_keys[self.current_key_idx]
            # Mask key in logs for security
            masked_key = key[:6] + "..." + key[-4:] if len(key) > 10 else "..."
            logger.info(f"Initializing Gemini client with key index {self.current_key_idx} ({masked_key})")
            self.client = genai.Client(api_key=key)
        else:
            raise ValueError(f"Unsupported LLM provider: {self.provider}")

    def rotate_key(self) -> bool:
        """Rotate to the next API key in the list."""
        self.current_key_idx = (self.current_key_idx + 1) % len(self.api_keys)
        logger.warning(f"Rotating to Gemini API key index {self.current_key_idx}")
        self._init_client()
        return True

    def generate(self, prompt: str, system_instruction: str = None, use_search: bool = False, response_schema=None) -> str:
        """Generate content from the LLM, with key-rotation on 429 errors."""
        from google.genai import types
        
        if self.provider != "gemini":
            raise NotImplementedError("Only Gemini provider is supported.")
            
        retries_keys = len(self.api_keys)
        
        while retries_keys > 0:
            try:
                config_args = {}
                if system_instruction:
                    config_args["system_instruction"] = system_instruction
                
                if use_search:
                    config_args["tools"] = [types.Tool(google_search=types.GoogleSearch())]
                    
                if response_schema:
                    config_args["response_mime_type"] = "application/json"
                    config_args["response_schema"] = response_schema
                    
                config = types.GenerateContentConfig(**config_args)
                
                response = self.client.models.generate_content(
                    model=self.model_name,
                    contents=prompt,
                    config=config
                )
                return response.text
                
            except Exception as e:
                err_str = str(e)
                if "429" in err_str or "RESOURCE_EXHAUSTED" in err_str or "quota" in err_str.lower():
                    logger.warning(f"API key index {self.current_key_idx} exhausted quota. Error: {e}")
                    self.rotate_key()
                    retries_keys -= 1
                    logger.info("Retrying request with rotated key...")
                else:
                    # Raise other exceptions immediately
                    raise e
                    
        raise Exception("All available Gemini API keys have exhausted their quota limits.")
