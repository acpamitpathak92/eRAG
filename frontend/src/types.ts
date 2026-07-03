import type { ChatAnswer } from "./api";

export interface UserMessage {
  role: "user";
  id: string;
  text: string;
}

export interface AssistantMessage {
  role: "assistant";
  id: string;
  answer: ChatAnswer;
}

export interface ErrorMessage {
  role: "error";
  id: string;
  text: string;
}

export type ChatMessage = UserMessage | AssistantMessage | ErrorMessage;
