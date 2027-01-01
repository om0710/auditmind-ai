// Everyday words for the terms the server uses. Display only: nothing here changes data.

export const STATUS: Record<string, string> = {
  open: "Not checked yet",
  investigating: "Being checked now",
  investigated: "Checked",
  awaiting_review: "Waiting for your answer",
  escalated: "Sent to the manager",
  approved: "You said: it is a problem",
  rejected: "You said: it is fine",
  failed: "The check did not finish",
};

export const VERDICT: Record<string, string> = {
  supported: "Looks true",
  contradicted: "Has a good explanation",
  inconclusive: "Not sure yet",
};

export const HELPER: Record<string, [string, string]> = {
  transaction_monitoring: ["Problem spotter", "Looks for strange bills and payments"],
  invoice_intelligence: ["Bill checker", "Checks the bill adds up"],
  contract_intelligence: ["Contract reader", "Finds what the contract allows"],
  policy_compliance: ["Rule checker", "Checks the company rules were followed"],
  vendor_intelligence: ["Seller checker", "Looks for links between sellers"],
  evidence_collection: ["Proof collector", "Attaches the records as proof"],
  financial_analysis: ["Money calculator", "Works out how much money is involved"],
  investigation_verification: ["Second checker", "Tries to show the problem is wrong"],
  report_generation: ["Summary writer", "Writes what was found"],
};

export const RULE: Record<string, string> = {
  PO_MISMATCH: "Bill is bigger than the order",
  DUP_INVOICE: "Same bill sent twice",
  DUP_PAYMENT: "Same bill paid twice",
  NO_APPROVAL: "Bought without a yes from a boss",
  OVER_THRESHOLD: "Boss approved more than allowed",
  SPLIT_PURCHASE: "Big purchase cut into small ones",
  NO_REFERENCE: "Money paid without a bill or order",
  AMOUNT_OUTLIER: "Payment much bigger than usual",
  SHARED_ACCOUNT: "Two sellers, one bank account",
  QTY_MISMATCH: "Charged for things not received",
  PRICE_ABOVE_CONTRACT: "Price higher than the contract",
  EXPENSE_LIMIT: "Claim over the limit",
  DUP_EXPENSE: "Same expense claimed twice",
};

// Case and alert titles are written by the server; swap the office words for plain ones.
const SWAPS: [RegExp, string][] = [
  [/purchase order/gi, "order"],
  [/\binvoices\b/gi, "bills"],
  [/\binvoice\b/gi, "bill"],
  [/\bvendors\b/gi, "sellers"],
  [/\bvendor\b/gi, "seller"],
  [/is above/g, "is bigger than"],
  [/Approver's limit exceeded for/g, "A boss approved more than allowed for"],
  [/\bpo-(?=\d)/g, "PO-"],
  [/\bINR /g, "₹"],
  [/Observed:/g, "What happened:"],
  [/Expected:/g, "Should be:"],
  [/No model review: contradicting evidence has not been checked\./g,
    "AI is off, so nobody has looked for a good explanation yet."],
];
export const plain = (text: string) => {
  const swapped = SWAPS.reduce((t, [from, to]) => t.replace(from, to), text);
  return swapped.charAt(0).toUpperCase() + swapped.slice(1);
};
