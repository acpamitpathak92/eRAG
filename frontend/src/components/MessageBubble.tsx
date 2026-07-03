import type { ChatMessage } from "../types";
import { AnswerCard } from "./AnswerCard";

export function MessageBubble({ message }: { message: ChatMessage }) {
  if (message.role === "user") {
    return (
      <div className="row row-user">
        <div className="bubble bubble-user">{message.text}</div>
      </div>
    );
  }

  if (message.role === "error") {
    return (
      <div className="row row-assistant">
        <div className="bubble bubble-error">{message.text}</div>
      </div>
    );
  }

  return (
    <div className="row row-assistant">
      <div className="bubble bubble-assistant">
        <AnswerCard answer={message.answer} />
      </div>
    </div>
  );
}
