import { InboxPage } from "@/components/messages/inbox";
import { Guard } from "@/components/shell/app-shell";

export default function Page() {
  return (
    <Guard>
      <InboxPage />
    </Guard>
  );
}
