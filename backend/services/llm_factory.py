import os
from typing import List, Dict, Any, Optional
import google.generativeai as genai
from groq import Groq
from core.config import settings
import structlog

logger = structlog.get_logger(__name__)

class LLMProvider:
    def __init__(self):
        # Initialize Gemini
        if settings.GEMINI_API_KEY and settings.GEMINI_API_KEY != "placeholder":
            genai.configure(api_key=settings.GEMINI_API_KEY)
        
        # Initialize Groq
        self.groq_client = None
        if settings.GROQ_API_KEY and settings.GROQ_API_KEY != "placeholder":
            self.groq_client = Groq(api_key=settings.GROQ_API_KEY)
            
        self.log = logger.bind(service="LLMProvider")

    async def generate_completion(
        self, 
        prompt: str, 
        system_prompt: Optional[str] = None,
        provider: str = None,
        model: str = None,
        temperature: float = 0.1
    ) -> str:
        provider = provider or settings.DEFAULT_PROVIDER
        
        if provider == "gemini":
            return await self._call_gemini(prompt, system_prompt, model, temperature)
        elif provider == "groq":
            return await self._call_groq(prompt, system_prompt, model, temperature)
        else:
            raise ValueError(f"Unsupported provider: {provider}")

    async def _call_gemini(self, prompt: str, system_prompt: str, model: str, temperature: float) -> str:
        model_name = model or settings.GEMINI_MODEL
        try:
            # Gemini 1.5 format
            full_model_name = model_name
            if not full_model_name.startswith("models/"):
                full_model_name = f"models/{model_name}"
                
            gemini_model = genai.GenerativeModel(
                model_name=full_model_name,
                system_instruction=system_prompt
            )
            
            response = gemini_model.generate_content(
                prompt,
                generation_config=genai.types.GenerationConfig(
                    temperature=temperature,
                )
            )
            return response.text
        except Exception as e:
            self.log.error("gemini_call_failed", error=str(e))
            raise

    async def _call_groq(self, prompt: str, system_prompt: str, model: str, temperature: float) -> str:
        if not self.groq_client:
            raise ValueError("Groq API key not configured")
            
        model_name = model or settings.GROQ_MODEL
        try:
            messages = []
            if system_prompt:
                messages.append({"role": "system", "content": system_prompt})
            messages.append({"role": "user", "content": prompt})
            
            completion = self.groq_client.chat.completions.create(
                model=model_name,
                messages=messages,
                temperature=temperature,
            )
            return completion.choices[0].message.content
        except Exception as e:
            self.log.error("groq_call_failed", error=str(e))
            raise

llm_provider = LLMProvider()
