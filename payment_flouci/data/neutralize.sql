-- disable flouci payment provider
UPDATE payment_provider
   SET flouci_public_key = NULL,
       flouci_private_key = NULL;
