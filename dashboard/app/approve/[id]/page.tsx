import Approver from "../Approver";

// Lane B's DecisionView.approval_link points here: /approve/{decision_id}
export default async function Page({ params }: { params: Promise<{ id: string }> }) {
  return <Approver focusId={(await params).id} />;
}
