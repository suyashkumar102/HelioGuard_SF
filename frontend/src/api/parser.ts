import { z, ZodError } from "zod";

export class ContractError extends Error {
  constructor(message: string, options?: { cause?: unknown }) {
    super(message, options);
    this.name = "ContractError";
  }
}

export function parseContract<T>(schema: z.ZodType<T>, value: unknown, label: string): T {
  try {
    return schema.parse(value);
  } catch (error) {
    if (error instanceof ZodError) {
      throw new ContractError(`${label} failed v0 contract validation`, { cause: error });
    }
    throw error;
  }
}
