"""Adapter registry. To support another framework, add an adapter class and list it here."""
from __future__ import annotations

from adapters.base_adapter import BaseAdapter


def all_adapters() -> list[BaseAdapter]:
    from adapters.django.adapter import DjangoAdapter
    from adapters.dotnet.adapter import DotNetAdapter
    from adapters.express.adapter import ExpressAdapter
    from adapters.fastapi.adapter import FastAPIAdapter
    from adapters.generic.adapter import GenericAdapter
    from adapters.laravel.adapter import LaravelAdapter
    from adapters.nestjs.adapter import NestJSAdapter
    from adapters.springboot.adapter import SpringBootAdapter

    return [SpringBootAdapter(), DjangoAdapter(), FastAPIAdapter(), DotNetAdapter(), LaravelAdapter(),
            NestJSAdapter(), ExpressAdapter(), GenericAdapter()]
