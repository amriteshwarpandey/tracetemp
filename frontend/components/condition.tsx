import { CONDITION } from "@/lib/model";

export function Condition({ value }: { value: string }) {
  const { label, icon, tone } = CONDITION[value] ?? CONDITION.unknown!;
  return (
    <span className={`inline-flex items-center gap-2 font-semibold ${tone}`}>
      <span aria-hidden="true" className="grid size-5 place-items-center rounded-full border-2 border-current text-xs leading-none">
        {icon}
      </span>
      {label}
    </span>
  );
}
