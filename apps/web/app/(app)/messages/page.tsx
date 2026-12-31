import { MessagesPage } from "@/components/messages/messages";
import { Guard } from "@/components/shell/app-shell";

export default function Page() {
  return (
    <Guard>
      <MessagesPage />
    </Guard>
  );
}
