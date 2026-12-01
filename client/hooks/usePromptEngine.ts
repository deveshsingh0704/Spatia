"use client";

import { useState, useRef, useCallback } from "react";
import { apiUrl } from "@/lib/api";
import { useAuth } from "@/context/AuthContext";

export interface EnhancedResult {
  prompt: string;
  negative_prompt: string;
}

/**
 * React hook for streaming architectural prompt enhancements from Qwen2.5-0.5B-Instruct
 * with AbortController cancellation and structured POSITIVE/NEGATIVE parsing.
 */
export function usePromptEngine() {
  const { fetchWithAuth } = useAuth();
  const [isEnhancing, setIsEnhancing] = useState(false);
  const [streamedText, setStreamedText] = useState("");
  const [suggestion, setSuggestion] = useState<EnhancedResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const abortControllerRef = useRef<AbortController | null>(null);

  const parseResult = (text: string): EnhancedResult => {
    const cleaned = text
      .replace(/\*+/g, "")
      .replace(/^\s*#+\s*/gm, "");

    const negParts = cleaned.split(
      /(?:(?:contextual\s+)?neg[a-z]*ives?(?:\s+(?:prompt|tags))?)\s*:\s*/i
    );
    let posPart = negParts[0] || "";
    const negPart = negParts.slice(1).join(" ").trim();

    posPart = posPart.replace(
      /^\s*(?:positives?(?:\s+prompt)?|enhanced\s+prompt|prompt)\s*:\s*/i,
      ""
    );

    let cleanPos = posPart
      .replace(/\s+/g, " ")
      .trim()
      .replace(/^["']|["']$/g, "")
      .replace(/,+$/, "");
    if (cleanPos.includes(",") && !cleanPos.endsWith(".") && cleanPos.length > 180) {
      cleanPos = cleanPos.slice(0, cleanPos.lastIndexOf(",")).trim();
    }

    let cleanNeg = negPart
      .replace(/\s+/g, " ")
      .trim()
      .replace(/^["']|["']$/g, "")
      .replace(/,+$/, "");
    if (cleanNeg.includes(",") && !cleanNeg.endsWith(".") && cleanNeg.length > 100) {
      cleanNeg = cleanNeg.slice(0, cleanNeg.lastIndexOf(",")).trim();
    }

    return {
      prompt: cleanPos || text.trim(),
      negative_prompt: cleanNeg || "ugly, blurry, distorted, low quality",
    };
  };

  const enhance = useCallback(
    async (rawPrompt: string) => {
      if (!rawPrompt.trim()) return;

      if (abortControllerRef.current) {
        abortControllerRef.current.abort();
      }
      const controller = new AbortController();
      abortControllerRef.current = controller;

      setIsEnhancing(true);
      setStreamedText("");
      setSuggestion(null);
      setError(null);

      try {
        const response = await fetchWithAuth(apiUrl("/api/prompt/enhance/stream"), {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ prompt: rawPrompt }),
          signal: controller.signal,
        });

        if (!response.ok) {
          let detail = "Failed to enhance prompt";
          try {
            const errJson = await response.json();
            if (errJson?.detail) detail = String(errJson.detail);
          } catch {}
          throw new Error(detail);
        }

        const reader = response.body?.getReader();
        const decoder = new TextDecoder();
        if (!reader) throw new Error("No readable stream returned");

        let accumulated = "";
        let buffer = "";
        let streamDone = false;

        while (!streamDone) {
          const { value, done } = await reader.read();
          if (done) break;

          buffer += decoder.decode(value, { stream: true });
          const frames = buffer.split("\n\n");
          buffer = frames.pop() ?? "";

          for (const frame of frames) {
            for (const rawLine of frame.split("\n")) {
              const line = rawLine.trim();
              if (!line.startsWith("data: ")) continue;
              const dataStr = line.slice(6).trim();
              if (dataStr === "[DONE]") {
                streamDone = true;
                break;
              }
              try {
                const parsed = JSON.parse(dataStr);
                if (parsed.error) {
                  throw new Error(String(parsed.error));
                }
                if (parsed.chunk) {
                  accumulated += parsed.chunk;
                  setStreamedText(accumulated);
                }
              } catch (e) {
                if (e instanceof Error && e.message && !e.message.includes("JSON")) {
                  throw e;
                }
              }
            }
          }
        }

        if (!controller.signal.aborted && accumulated.trim()) {
          setSuggestion(parseResult(accumulated));
        }
      } catch (err: unknown) {
        if (err instanceof Error && err.name === "AbortError") {
          return;
        }
        const message = err instanceof Error ? err.message : "Enhancement failed";
        setError(message);
      } finally {
        if (abortControllerRef.current === controller) {
          setIsEnhancing(false);
        }
      }
    },
    [fetchWithAuth]
  );

  const dismiss = useCallback(() => {
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
      abortControllerRef.current = null;
    }
    setSuggestion(null);
    setStreamedText("");
    setIsEnhancing(false);
    setError(null);
  }, []);

  return {
    isEnhancing,
    streamedText,
    suggestion,
    error,
    enhance,
    dismiss,
  };
}

